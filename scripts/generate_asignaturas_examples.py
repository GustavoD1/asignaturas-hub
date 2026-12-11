"""Generate validated example JSON from the University of Seville official catalog.

Run from the repository root inside the development container:
    python scripts/generate_asignaturas_examples.py

Network access is required ONLY for this one-time generation step. The seeder
uses the committed JSON files and does not access the network.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import time
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.features.asignatura.validators import validate_asignatura_json

PLAN_URL = (
    "https://www.us.es/estudiar/que-estudiar/oferta-de-grados/"
    "grado-en-ingenieria-informatica-ingenieria-del-software"
)
EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "app/features/asignatura/asignaturas_examples"

# Snapshot of the 47 subjects in the official degree plan (consulted 2026-12-08).
# The individual official detail page supplies duration, department and teachers.
# Columns: year, code, name, ECTS, type (FB/OB/OP/TFG).
PLAN = """\
1|2050006|Administración de Empresas|6|FB
1|2050007|Álgebra Lineal y Numérica|6|FB
1|2050002|Cálculo Infinitesimal y Numérico|6|FB
1|2050003|Circuitos Electrónicos Digitales|6|FB
1|2050008|Estadística|6|FB
1|2050009|Estructura de Computadores|6|FB
1|2050001|Fundamentos de Programación|12|FB
1|2050004|Fundamentos Físicos de la Informática|6|FB
1|2050005|Introducción a la Matemática Discreta|6|FB
2|2050010|Análisis y Diseño de Datos y Algoritmos|12|OB
2|2050015|Arquitectura de Computadores|6|OB
2|2050016|Arquitectura e Integración de Sistemas Software|6|OB
2|2050046|Introducción a la Ingeniería del Software y los Sistemas de Información I|6|OB
2|2050047|Introducción a la Ingeniería del Software y los Sistemas de Información II|6|OB
2|2050012|Lógica Informática|6|OB
2|2050017|Matemática Discreta|6|OB
2|2050013|Redes de Computadores|6|OB
2|2050014|Sistemas Operativos|6|OB
3|2050023|Arquitectura y Servicios de Redes|6|OB
3|2050048|Diseño y Pruebas I|6|OB
3|2050049|Diseño y Pruebas II|6|OB
3|2050020|Ingeniería de Requisitos|6|OB
3|2050024|Inteligencia Artificial|6|OB
3|2050021|Modelado y Simulación Numérica|6|OB
3|2050025|Modelado y Visualización Gráfica|6|OB
3|2050022|Procesamiento de Señales Multimedia|6|OB
3|2050050|Proceso Software y Gestión I|6|OB
3|2050051|Proceso Software y Gestión II|6|OB
4|2050027|Acceso Inteligente a la Información|6|OP
4|2050028|Ampliación de Administración de Empresas|6|OP
4|2050029|Aplicaciones de Soft Computing|6|OP
4|2050037|Complementos de Bases de Datos|6|OP
4|2050030|Criptografía|6|OP
4|2050031|Derecho en la Informática|6|OP
4|2050038|Estadística Computacional|6|OP
4|2050032|Evolución y Gestión de la Configuración|6|OB
4|2050033|Gestión de la Producción|6|OP
4|2050039|Ingeniería del Software y Práctica Profesional|6|OB
4|2050034|Métodos Cuantitativos de Gestión|6|OP
4|2050041|Optimización de Sistemas|6|OP
4|2050035|Planificación y Gestión de Proyectos Informáticos|6|OB
4|2050026|Prácticas Externas|6|OP
4|2050042|Procesamiento de Imágenes Digitales|6|OP
4|2050043|Seguridad en Sistemas Informáticos y en Internet|6|OP
4|2050036|Tecnología, Informática y Sociedad|6|OP
4|2050044|Teledetección|6|OP
4|2050045|Trabajo Fin de Grado|12|TFG
"""


@dataclass(frozen=True)
class PlanSubject:
    curso: int
    codigo: str
    nombre: str
    creditos: float
    tipo_formacion: str

    @property
    def url(self):
        return f"{PLAN_URL}/{self.codigo}"


def plan_subjects():
    rows = [PlanSubject(int(a), b, c, float(d), e) for line in PLAN.strip().splitlines()
            for a, b, c, d, e in [line.split("|")]]
    assert len(rows) == 47, f"Expected 47 official entries, got {len(rows)}"
    assert len({item.codigo for item in rows}) == len(rows), "Duplicate plan code"
    return rows


def canonical(text):
    normalized = unicodedata.normalize("NFKD", text)
    return " ".join("".join(c for c in normalized if not unicodedata.combining(c)).casefold().split())


class TextTokens(HTMLParser):
    """Capture visible text with whether it came from an HTML link."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tokens = []
        self._ignored = 0
        self._links = []
        self._headings = []
        self.h1_titles = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._ignored += 1
        if tag == "a":
            self._links.append(dict(attrs).get("href"))
        if tag == "h1":
            self._headings.append([])

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._ignored:
            self._ignored -= 1
        if tag == "a" and self._links:
            self._links.pop()
        if tag == "h1" and self._headings:
            result = " ".join(self._headings.pop()).strip()
            if result:
                self.h1_titles.append(result)

    def handle_data(self, data):
        if self._ignored:
            return
        value = " ".join(data.split())
        if value:
            self.tokens.append((value, bool(self._links and self._links[-1])))
            if self._headings:
                self._headings[-1].append(value)


def field_after(tokens, label, from_index=0):
    for i, (value, _is_link) in enumerate(tokens[from_index:], start=from_index):
        cleaned = value.strip().rstrip(":").strip()
        if canonical(cleaned) == canonical(label):
            if i + 1 >= len(tokens):
                break
            return tokens[i + 1][0]
        if canonical(cleaned).startswith(canonical(label) + " "):
            return cleaned[len(label):].strip(" :")
    raise ValueError(f"Missing official field: {label}")


def parse_detail_page(html: str, plan: PlanSubject):
    parser = TextTokens()
    parser.feed(html)
    tokens = parser.tokens

    # Verify a subject-specific detail page, not a generic error page.
    if not any(canonical(title) == canonical(plan.nombre) for title in parser.h1_titles):
        raise ValueError(f"Official page heading does not match {plan.codigo}: {parser.h1_titles}")

    start = next((i for i, (v, _) in enumerate(tokens) if canonical(v) == "datos de la asignatura"), -1)
    if start < 0:
        raise ValueError(f"Missing subject detail section in {plan.url}")

    curso = int(field_after(tokens, "Curso", start))
    caracter = canonical(field_after(tokens, "Carácter", start))
    duracion_text = canonical(field_after(tokens, "Duración", start))
    creditos = float(field_after(tokens, "Créditos Totales", start).replace(",", "."))
    departamento = field_after(tokens, "Departamento Responsable", start).strip()

    formation_map = {
        "formacion basica": "FB",
        "obligatoria": "OB",
        "optativa": "OP",
        "trabajo fin de grado": "TFG",
    }
    tipo = formation_map.get(caracter)
    if tipo != plan.tipo_formacion or curso != plan.curso or creditos != plan.creditos:
        raise ValueError(
            f"Official plan/detail discrepancy for {plan.codigo}: "
            f"year={curso} type={tipo} credits={creditos}"
        )

    if "anual" in duracion_text:
        duracion = "A"
    elif "primer cuatrimestre" in duracion_text or "primer semestre" in duracion_text:
        duracion = "C1"
    elif "segundo cuatrimestre" in duracion_text or "segundo semestre" in duracion_text:
        duracion = "C2"
    else:
        raise ValueError(f"Unrecognized duration for {plan.codigo}: {duracion_text}")

    # Names are linked on official pages, between the teachers section and
    # the next (programmes/projects) section. An empty list is valid if a
    # page does not list any names; NEVER create invented teachers.
    teachers_start = next(
        (i for i, (v, _) in enumerate(tokens[start:], start=start)
         if canonical(v) == "profesores"),
        None,
    )
    profesores = []
    if teachers_start is not None:
        teachers_end = next(
            (i for i, (v, _) in enumerate(tokens[teachers_start + 1:], start=teachers_start + 1)
             if canonical(v) == "programas y proyectos"),
            len(tokens),
        )
        profesores = list(dict.fromkeys(
            name for name, link in tokens[teachers_start:teachers_end]
            if link and len(name.split()) >= 2 and canonical(name) not in ("profesores",)
        ))

    result = {
        "codigo": plan.codigo,
        "nombre": plan.nombre,
        "curso": plan.curso,
        "duracion": duracion,
        "creditos": plan.creditos,
        "tipo_formacion": plan.tipo_formacion,
        "departamento": departamento,
        "profesores": profesores,
        "url_ficha": plan.url,
    }
    validate_asignatura_json(json.dumps(result, ensure_ascii=False))
    return result


def download_detail(url):
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; academic-seeder/1.0; educational project)",
        "Accept-Language": "es-ES,es;q=0.9",
    })
    with urlopen(request, timeout=30) as resp:
        if resp.status != 200 or resp.url.split("?")[0].rstrip("/") != url.rstrip("/"):
            raise ValueError(f"Unexpected HTTP response/redirect for {url}: {resp.status} {resp.url}")
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overwrite", action="store_true", help="Replace a previous snapshot")
    args = parser.parse_args()

    if any(EXAMPLES_DIR.glob("*.json")) and not args.overwrite:
        raise SystemExit("Examples already exist; use --overwrite only after reviewing changes")

    rows = plan_subjects()
    with tempfile.TemporaryDirectory(prefix="asignaturas-us-") as temp_dir:
        temp_path = Path(temp_dir)
        for position, row in enumerate(rows, start=1):
            try:
                data = parse_detail_page(download_detail(row.url), row)
            except (ValueError, HTTPError, URLError) as exc:
                raise SystemExit(f"FAILED on {row.codigo} ({row.url}): {exc}") from exc
            (temp_path / f"{row.codigo}.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(f"[{position:02d}/{len(rows)}] {row.codigo} {row.nombre} ({len(data['profesores'])} teachers)")
            if position < len(rows):
                time.sleep(0.35)

        # All files validated before copying any file into the repository.
        EXAMPLES_DIR.mkdir(parents=True, exist_ok=True)
        for item in temp_path.glob("*.json"):
            shutil.copyfile(item, EXAMPLES_DIR / item.name)
        print(f"Done: {len(rows)} validated JSON files in {EXAMPLES_DIR}")


if __name__ == "__main__":
    main()
