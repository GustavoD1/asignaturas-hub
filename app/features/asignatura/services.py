import hashlib
import logging
import os
import shutil
import re

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4
from app import db
from werkzeug.utils import secure_filename
from tempfile import TemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from splent_framework.services.BaseService import BaseService

from app.features.asignatura.repositories import AsignaturaRepository
from app.features.asignatura.validators import (
    AsignaturaValidationError,
    validate_asignatura_json,
)
from app.features.asignatura.models import Asignatura, AsignaturaDataset, AsignaturaFile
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
        # el lote se guarda completo
        # un JSON inválido impide guardar el resto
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
            # necesitamos el ID para nombrar la carpeta antes de confirmar la transacción
            db.session.flush()
            dataset_id = dataset.id

            folder = (
                Path(os.getenv("WORKING_DIR", ""))
                / "uploads"
                / f"user_{user_id}"
                / f"dataset_{dataset_id}"
            )
            folder.mkdir(parents=True, exist_ok=False)
            dataset_folder = folder

            for archivo in archivos_validados:
                datos = archivo.data
                dataset.asignaturas.append(
                    Asignatura(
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

                # guardamos los bytes originales para la descarga y la sincronización
                # el prefijo único evita sobrescribir archivos con el mismo nombre

                stem = secure_filename(Path(archivo.original_name).stem)
                stem = stem[:80] or "asignatura"
                name = f"{uuid4().hex}_{stem}.json"
                (folder / name).write_bytes(archivo.content)

                dataset.asignatura_files.append(
                    AsignaturaFile(
                        name=name,
                        checksum=hashlib.sha256(archivo.content).hexdigest(),
                        size=len(archivo.content),
                    )
                )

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

    def build_download_archive(self, dataset):
        folder = (
            Path(os.getenv("WORKING_DIR", ""))
            / "uploads"
            / f"user_{dataset.user_id}"
            / f"dataset_{dataset.id}"
        )

        archive = TemporaryFile(mode="w+b")
        try:
            with ZipFile(archive, mode="w", compression=ZIP_DEFLATED) as zip_file:
                used_names = set()

                for archivo in dataset.files():
                    # Quitamos el prefijo interno solo del nombre visible en el ZIP.
                    visible_name = re.sub(r"^[0-9a-f]{32}_", "", archivo.name, count=1)
                    visible_path = Path(visible_name)
                    candidate = visible_name
                    counter = 1

                    # En Windows los nombres que solo difieren en mayúsculas colisionan.
                    while candidate.casefold() in used_names:
                        candidate = f"{visible_path.stem} ({counter}){visible_path.suffix}"
                        counter += 1

                    used_names.add(candidate.casefold())
                    zip_file.write(folder / archivo.name, arcname=candidate)

            archive.seek(0)
            return archive
        except Exception:
            archive.close()
            raise