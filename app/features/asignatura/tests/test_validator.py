import json

import pytest

from app.features.asignatura.validators import (
    AsignaturaValidationError,
    validate_asignatura,
    validate_asignatura_json,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def valid_asignatura():
    return {
        "codigo": "2050006",
        "nombre": "Fundamentos de Programación",
        "curso": 1,
        "duracion": "A",
        "creditos": 12.0,
        "tipo_formacion": "FB",
        "departamento": "Lenguajes y Sistemas Informáticos",
        "profesores": ["Nombre Apellido 1", "Nombre Apellido 2"],
        "url_ficha": "https://www.us.es/2050006",
    }


def test_valid_asignatura(valid_asignatura):
    assert validate_asignatura(valid_asignatura) == valid_asignatura


def test_valid_json_file_content(valid_asignatura):
    valid_asignatura["codigo"] = "0050006"
    content = json.dumps(valid_asignatura, ensure_ascii=False).encode("utf-8")

    assert validate_asignatura_json(content) == valid_asignatura


@pytest.mark.parametrize("content", ["{invalid json", b"\xff"])
def test_invalid_json(content):
    with pytest.raises(AsignaturaValidationError, match="JSON válido"):
        validate_asignatura_json(content)


def test_json_is_not_an_object():
    with pytest.raises(AsignaturaValidationError, match="objeto de asignatura"):
        validate_asignatura_json("[]")


@pytest.mark.parametrize(
    "field",
    [
        "codigo",
        "nombre",
        "curso",
        "duracion",
        "creditos",
        "tipo_formacion",
        "departamento",
        "profesores",
        "url_ficha",
    ],
)
def test_missing_required_field(valid_asignatura, field):
    del valid_asignatura[field]

    with pytest.raises(AsignaturaValidationError, match=field):
        validate_asignatura(valid_asignatura)


@pytest.mark.parametrize(
    "codigo",
    [2050006, "205006", "20500060", "20500A6", "2050006 ", "２０５０００６"],
)
def test_invalid_codigo(valid_asignatura, codigo):
    valid_asignatura["codigo"] = codigo

    with pytest.raises(AsignaturaValidationError, match="exactamente 7 cifras"):
        validate_asignatura(valid_asignatura)


@pytest.mark.parametrize("duracion", ["A", "C1", "C2"])
def test_valid_duracion(valid_asignatura, duracion):
    valid_asignatura["duracion"] = duracion

    assert validate_asignatura(valid_asignatura)["duracion"] == duracion


@pytest.mark.parametrize("tipo_formacion", ["FB", "OB", "OP", "TFG"])
def test_valid_tipo_formacion(valid_asignatura, tipo_formacion):
    valid_asignatura["tipo_formacion"] = tipo_formacion

    assert validate_asignatura(valid_asignatura)["tipo_formacion"] == tipo_formacion


@pytest.mark.parametrize(
    "field, value",
    [
        ("nombre", ""),
        ("nombre", "x" * 256),
        ("curso", 0),
        ("curso", "1"),
        ("curso", True),
        ("duracion", ""),
        ("duracion", "C3"),
        ("duracion", "Anual"),
        ("duracion", "a"),
        ("creditos", -6),
        ("creditos", 0),
        ("creditos", "12"),
        ("creditos", True),
        ("creditos", float("nan")),
        ("creditos", float("inf")),
        ("tipo_formacion", ""),
        ("tipo_formacion", "PE"),
        ("tipo_formacion", "Formación básica"),
        ("tipo_formacion", "fb"),
        ("departamento", ""),
        ("profesores", "Profesor 1"),
        ("profesores", [123]),
        ("profesores", [""]),
        ("url_ficha", "url-invalida"),
        ("url_ficha", "ftp://example.com"),
    ],
)
def test_invalid_field_value(valid_asignatura, field, value):
    valid_asignatura[field] = value

    with pytest.raises(AsignaturaValidationError):
        validate_asignatura(valid_asignatura)
