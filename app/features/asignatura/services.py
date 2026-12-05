import hashlib
import logging
import os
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

    def create_from_form(self, form, user_id, archivos_validados):
        dataset_folder = None

        try:
            metadata = DSMetaData(**form.get_dsmetadata())
            metadata.authors = [
                Author(**author_data) for author_data in form.get_authors()
            ]

            dataset = AsignaturaDataset(user_id=user_id, ds_meta_data=metadata)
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

    def update_from_form(self, dataset, form, archivos_validados):
        written_paths = []
        previous_paths = []

        try:
            metadata = dataset.ds_meta_data
            for field, value in form.get_dsmetadata().items():
                setattr(metadata, field, value)

            previous_authors = list(metadata.authors)
            metadata.authors = [
                Author(**author_data) for author_data in form.get_authors()
            ]
            for author in previous_authors:
                db.session.delete(author)

            if archivos_validados:
                folder = self._dataset_folder(dataset)
                previous_paths = [
                    folder / archivo.name for archivo in dataset.asignatura_files
                ]

                # delete-orphan elimina las filas anteriores dentro de la
                # transacción. Los archivos antiguos siguen en disco hasta el commit.
                dataset.asignaturas.clear()
                dataset.asignatura_files.clear()

                self._append_files(
                    dataset, folder, archivos_validados, written_paths
                )

            db.session.commit()
        except Exception:
            db.session.rollback()
            self._remove_files(written_paths)
            raise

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
        return (
            Path(os.getenv("WORKING_DIR", ""))
            / "uploads"
            / f"user_{dataset.user_id}"
            / f"dataset_{dataset.id}"
        )

    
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