import hashlib
import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryFile
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from splent_framework.services.BaseService import BaseService
from werkzeug.utils import secure_filename

from app import db
from app.features.asignatura.models import Asignatura, AsignaturaDataset, AsignaturaFile
from app.features.asignatura.repositories import AsignaturaRepository
from app.features.asignatura.validators import (
    AsignaturaValidationError,
    validate_asignatura_json,
)
from app.features.dataset.models import Author, DSMetaData
from app.features.dataset.storage import dataset_upload_dir
from app.features.explore.search_sync import commit_dataset_change
from app.features.zenodo.services import ZenodoService

logger = logging.getLogger(__name__)

MAX_BYTES_POR_ARCHIVO = 1024 * 1024


@dataclass(frozen=True)
class ValidatedAsignaturaFile:
    original_name: str
    content: bytes
    data: dict


class AsignaturaService(BaseService):
    def __init__(self):
        super().__init__(AsignaturaRepository())

    def validate_upload(self, archivos):
        archivos_validados = []
        errores = []

        for archivo in archivos:
            nombre = archivo.filename or ""

            if not nombre.lower().endswith(".json"):
                errores.append(f"{nombre}: se esperaba un archivo .json.")
                continue

            contenido = archivo.read(MAX_BYTES_POR_ARCHIVO + 1)
            if len(contenido) > MAX_BYTES_POR_ARCHIVO:
                errores.append(f"{nombre}: el archivo supera 1 MiB.")
                continue

            try:
                datos = validate_asignatura_json(contenido)
            except AsignaturaValidationError as error:
                errores.append(f"{nombre}: {error}")
                continue

            archivos_validados.append(
                ValidatedAsignaturaFile(
                    original_name=nombre,
                    content=contenido,
                    data=datos,
                )
            )

        # El lote se guarda completo. Un JSON inválido impide guardar el resto.
        if errores:
            return [], errores

        return archivos_validados, []

    def create_from_form(self, form, current_user, archivos_validados):
        dataset_folder = None

        try:
            metadata = DSMetaData(**form.get_dsmetadata())
            profile = current_user.profile
            main_author = {
                "name": f"{profile.surname}, {profile.name}",
                "affiliation": profile.affiliation,
                "orcid": profile.orcid,
            }
            metadata.authors = [Author(**data) for data in [main_author, *form.get_authors()]]

            dataset = AsignaturaDataset(
                user_id=current_user.id,
                ds_meta_data=metadata,
            )
            db.session.add(dataset)

            # Necesitamos el ID de la carpeta antes de confirmar la transacción.
            db.session.flush()
            dataset_id = dataset.id

            folder = self._dataset_folder(dataset)
            folder.mkdir(parents=True, exist_ok=False)
            dataset_folder = folder

            self._append_files(dataset, folder, archivos_validados, [])

            db.session.commit()
            return dataset_id
        except Exception:
            db.session.rollback()
            if dataset_folder is not None:
                try:
                    shutil.rmtree(dataset_folder)
                except OSError:
                    logger.exception(
                        "Could not clean up asignatura upload folder %s",
                        dataset_folder,
                    )
            raise

    def update_from_form(self, dataset, form, archivos_validados, remove_file_ids):
        files_by_id = {archivo.id: archivo for archivo in dataset.asignatura_files}
        remove_ids = set(remove_file_ids)

        if not remove_ids.issubset(files_by_id):
            raise AsignaturaValidationError("Alguno de los archivos seleccionados no pertenece a este dataset.")

        if len(files_by_id) - len(remove_ids) + len(archivos_validados) < 1:
            raise AsignaturaValidationError("El dataset debe conservar al menos un archivo JSON.")

        subjects_by_file_id = {subject.asignatura_file_id: subject for subject in dataset.asignaturas}
        folder = self._dataset_folder(dataset)
        written_paths = []
        previous_paths = []

        try:
            for field, value in form.get_dsmetadata().items():
                setattr(dataset.ds_meta_data, field, value)

            # Los autores se guardan al crear el dataset, igual que en UVL.
            for file_id in remove_ids:
                stored_file = files_by_id[file_id]
                subject = subjects_by_file_id[file_id]
                previous_paths.append(folder / stored_file.name)
                dataset.asignaturas.remove(subject)
                dataset.asignatura_files.remove(stored_file)

            self._append_files(dataset, folder, archivos_validados, written_paths)
            if dataset.ds_meta_data.dataset_doi:
                commit_dataset_change(dataset.id)
            else:
                db.session.commit()
        except Exception:
            db.session.rollback()
            self._remove_files(written_paths)
            raise

        # Los JSON anteriores se retiran después de confirmar los cambios.
        self._remove_files(previous_paths)

    def list_download_files(self, dataset):
        """Devuelve cada archivo junto al nombre que verá el usuario."""
        used_names = set()
        files = []

        for archivo in dataset.files():
            # El prefijo identifica al archivo en disco. La pantalla y el ZIP
            # comparten el nombre visible, con sufijos cuando hay duplicados.
            visible_name = re.sub(r"^[0-9a-f]{32}_", "", archivo.name, count=1)
            visible_path = Path(visible_name)
            candidate = visible_name
            counter = 1

            while candidate.casefold() in used_names:
                candidate = f"{visible_path.stem} ({counter}){visible_path.suffix}"
                counter += 1

            used_names.add(candidate.casefold())
            files.append((archivo, candidate))

        return files

    def build_download_archive(self, dataset):
        folder = self._dataset_folder(dataset)
        archive = TemporaryFile(mode="w+b")

        try:
            with ZipFile(archive, mode="w", compression=ZIP_DEFLATED) as zip_file:
                for archivo, visible_name in self.list_download_files(dataset):
                    zip_file.write(folder / archivo.name, arcname=visible_name)

            archive.seek(0)
            return archive
        except Exception:
            archive.close()
            raise

    def _dataset_folder(self, dataset):
        return dataset_upload_dir(dataset.user_id, dataset.id)

    def _append_files(self, dataset, folder, archivos_validados, written_paths):
        for archivo in archivos_validados:
            datos = archivo.data
            stem = secure_filename(Path(archivo.original_name).stem)[:80]
            name = f"{uuid4().hex}_{stem or 'asignatura'}.json"
            path = folder / name

            # Registramos la ruta antes de escribir para limpiar una escritura parcial.
            written_paths.append(path)
            path.write_bytes(archivo.content)

            stored_file = AsignaturaFile(
                name=name,
                checksum=hashlib.sha256(archivo.content).hexdigest(),
                size=len(archivo.content),
            )
            dataset.asignatura_files.append(stored_file)

            # Cada JSON original queda vinculado a la ficha que salió de él.
            dataset.asignaturas.append(
                Asignatura(
                    archivo=stored_file,
                    codigo=datos["codigo"],
                    nombre=datos["nombre"],
                    curso=datos["curso"],
                    duracion=datos["duracion"],
                    creditos=datos["creditos"],
                    tipo_formacion=datos["tipo_formacion"],
                    departamento=datos["departamento"],
                    profesores=datos["profesores"],
                    url_ficha=datos["url_ficha"],
                )
            )

    def _remove_files(self, paths):
        for path in paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.exception("Could not remove asignatura file %s", path)

    def publish_to_zenodo(self, dataset):
        metadata = dataset.ds_meta_data
        if metadata.dataset_doi:
            return metadata.dataset_doi

        folder = self._dataset_folder(dataset)
        files = self.list_download_files(dataset)

        # Detectamos archivos ausentes antes de crear un depósito externo.
        if not files or any(not (folder / file.name).is_file() for file, _ in files):
            raise AsignaturaValidationError("Faltan archivos del dataset. Revisa los JSON antes de publicar.")

        zenodo = ZenodoService()
        try:
            if metadata.deposition_id is None:
                deposition = zenodo.create_new_deposition(dataset, source_keyword="asignaturas")
                metadata.deposition_id = deposition["id"]
                metadata.zenodo_api_url = zenodo.ZENODO_API_URL
                db.session.commit()
            else:
                if metadata.zenodo_api_url != zenodo.ZENODO_API_URL:
                    raise AsignaturaValidationError(
                        "No se puede reanudar la publicación con esta configuración de Zenodo. "
                        "Comprueba el servicio en el que se creó el depósito."
                    )
                deposition = zenodo.get_deposition(metadata.deposition_id)

            deposition_id = metadata.deposition_id
            doi = deposition.get("doi")

            if not doi:
                uploaded_names = {file.get("filename") or file.get("name") for file in deposition.get("files", [])}
                for file, visible_name in files:
                    if visible_name not in uploaded_names:
                        zenodo.upload_local_file(deposition_id, folder / file.name, visible_name)

                published = zenodo.publish_deposition(deposition_id)
                doi = published.get("doi") or zenodo.get_doi(deposition_id)

            if not doi:
                raise RuntimeError("Zenodo did not return a DOI after publication")

            metadata.dataset_doi = doi
            commit_dataset_change(dataset.id)
            return doi
        except Exception:
            db.session.rollback()
            raise
