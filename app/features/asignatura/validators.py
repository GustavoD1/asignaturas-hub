import json
import math
import re
from urllib.parse import urlparse

from app.features.asignatura.constants import DURACIONES, TIPOS_FORMACION


class AsignaturaValidationError(ValueError):
    """Error de validación de una asignatura."""


def validate_asignatura(data):
    """Valida un objeto de asignatura y devuelve sus datos."""
    if not isinstance(data, dict):
        raise AsignaturaValidationError(
            "El JSON debe contener un objeto de asignatura."
        )

    required_fields = {
        "codigo",
        "nombre",
        "curso",
        "duracion",
        "creditos",
        "tipo_formacion",
        "departamento",
        "profesores",
        "url_ficha",
    }
    missing_fields = required_fields - data.keys()

    if missing_fields:
        fields = ", ".join(sorted(missing_fields))
        raise AsignaturaValidationError(f"Faltan campos obligatorios: {fields}.")

    codigo = data["codigo"]
    if not isinstance(codigo, str) or re.fullmatch(r"[0-9]{7}", codigo) is None:
        raise AsignaturaValidationError(
            "El código debe ser un texto de exactamente 7 cifras."
        )

    text_fields = {
        "nombre": 255,
        "duracion": 50,
        "tipo_formacion": 50,
        "departamento": 255,
    }

    for field, max_length in text_fields.items():
        value = data[field]

        if not isinstance(value, str) or not value.strip():
            raise AsignaturaValidationError(
                f"El campo '{field}' debe ser un texto no vacío."
            )

        if len(value) > max_length:
            raise AsignaturaValidationError(
                f"El campo '{field}' supera los {max_length} caracteres."
            )

    if data["duracion"] not in DURACIONES:
        raise AsignaturaValidationError("La duración debe ser A, C1 o C2.")

    if data["tipo_formacion"] not in TIPOS_FORMACION:
        raise AsignaturaValidationError("El tipo de formación debe ser FB, OB, OP o TFG.")

    curso = data["curso"]
    if type(curso) is not int or curso < 1:
        raise AsignaturaValidationError("El curso debe ser un número entero positivo.")

    creditos = data["creditos"]
    if (
        type(creditos) not in (int, float)
        or creditos <= 0
        or creditos > 1e308
        or not math.isfinite(creditos)
    ):
        raise AsignaturaValidationError("Los créditos deben ser un número positivo y finito.")

    profesores = data["profesores"]
    if not isinstance(profesores, list):
        raise AsignaturaValidationError("Los profesores deben estar en una lista.")

    if not all(
        isinstance(profesor, str) and profesor.strip()
        for profesor in profesores
    ):
        raise AsignaturaValidationError("Cada profesor debe ser un nombre no vacío.")

    url = data["url_ficha"]
    if not isinstance(url, str):
        raise AsignaturaValidationError("La URL de la ficha debe ser un texto.")

    try:
        parsed_url = urlparse(url)
        valid_url = (
            parsed_url.scheme in ("http", "https")
            and bool(parsed_url.hostname)
            and not any(char.isspace() for char in url)
        )
    except ValueError:
        valid_url = False

    if not valid_url:
        raise AsignaturaValidationError("La URL de la ficha debe ser una URL HTTP o HTTPS válida.")

    return data


def validate_asignatura_json(content):
    """Lee y valida el contenido de un archivo JSON."""
    try:
        data = json.loads(content)
    except (ValueError, RecursionError) as error:
        raise AsignaturaValidationError("El archivo no contiene un JSON válido.") from error

    return validate_asignatura(data)