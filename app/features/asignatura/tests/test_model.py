import pytest

from app.features.asignatura.models import (
    Asignatura,
    AsignaturaDataset,
    AsignaturaFile,
)
from app.features.dataset.models import BaseDataset

pytestmark = pytest.mark.unit


def test_asignatura_dataset_inherits_base_dataset():
    dataset = AsignaturaDataset()

    assert isinstance(dataset, BaseDataset)


def test_asignatura_dataset_type():
    dataset = AsignaturaDataset()

    assert dataset.dataset_type == "asignatura"


def test_asignatura_to_dict():
    asignatura = Asignatura(
        codigo="2050006",
        nombre="Fundamentos de Programación",
        curso=1,
        duracion="A",
        creditos=12.0,
        tipo_formacion="FB",
        departamento="Lenguajes y Sistemas Informáticos",
        profesores=["Profesor 1", "Profesor 2"],
        url_ficha="https://www.us.es/2050006",
    )

    assert asignatura.to_dict() == {
        "codigo": "2050006",
        "nombre": "Fundamentos de Programación",
        "curso": 1,
        "duracion": "A",
        "creditos": 12.0,
        "tipo_formacion": "FB",
        "departamento": "Lenguajes y Sistemas Informáticos",
        "profesores": ["Profesor 1", "Profesor 2"],
        "url_ficha": "https://www.us.es/2050006",
    }


def test_dataset_asignaturas_relationship():
    dataset = AsignaturaDataset()
    asignatura = Asignatura(codigo="2050006")

    dataset.asignaturas.append(asignatura)

    assert len(dataset.asignaturas) == 1
    assert dataset.asignaturas[0] is asignatura
    assert asignatura.dataset is dataset


def test_dataset_files():
    dataset = AsignaturaDataset()

    archivo = AsignaturaFile(
        name="asignatura.json",
        checksum="checksum_example",
        size=1024,
    )

    dataset.asignatura_files.append(archivo)

    assert dataset.files() == [archivo]
    assert archivo.dataset is dataset


def test_empty_dataset_file_metrics():
    dataset = AsignaturaDataset()

    assert dataset.files() == []
    assert dataset.get_files_count() == 0
    assert dataset.get_file_total_size() == 0


def test_dataset_file_metrics():
    dataset = AsignaturaDataset()

    dataset.asignatura_files.extend(
        [
            AsignaturaFile(
                name="asignatura1.json",
                checksum="checksum1",
                size=1024,
            ),
            AsignaturaFile(
                name="asignatura2.json",
                checksum="checksum2",
                size=2048,
            ),
        ]
    )

    assert dataset.get_files_count() == 2
    assert dataset.get_file_total_size() == 3072
