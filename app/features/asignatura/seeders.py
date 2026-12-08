"""Offline example seeder for the University of Seville software engineering degree.

The snapshot in ``asignaturas_examples`` is generated and reviewed separately.
This seeder makes no HTTP requests and can be safely rerun.
"""

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path

from splent_framework.seeders.BaseSeeder import BaseSeeder

from app import db
from app.features.asignatura.models import Asignatura, AsignaturaDataset, AsignaturaFile
from app.features.asignatura.validators import validate_asignatura_json
from app.features.auth.models import User
from app.features.dataset.models import Author, DSMetaData, PublicationType

EXAMPLES_DIR = Path(__file__).resolve().parent / "asignaturas_examples"
SEED_TITLE = "DEMO (DOI ficticio): Asignaturas de Ingeniería del Software - US"
# This is a deliberately fictitious DOI used exclusively by example seeders.
# Explore requires a non-null dataset_doi for visibility. Never publish this.
SEED_DEMO_DOI = "10.1234/demo-asignaturas-ingenieria-software-us"
EXPECTED_SUBJECTS = 47


def load_example_subjects(directory=EXAMPLES_DIR):
    """Return validated source bytes and subject dictionaries, without DB access."""
    examples = sorted(Path(directory).glob("*.json"))
    if len(examples) != EXPECTED_SUBJECTS:
        raise ValueError(f"Expected {EXPECTED_SUBJECTS} JSON examples, found {len(examples)}")

    records = []
    seen_codes = set()
    for path in examples:
        content = path.read_bytes()
        subject = validate_asignatura_json(content)
        if subject["codigo"] != path.stem:
            raise ValueError(f"File {path.name}: code {subject['codigo']} does not match filename")
        if subject["codigo"] in seen_codes:
            raise ValueError(f"Duplicate subject code {subject['codigo']}")
        seen_codes.add(subject["codigo"])
        records.append((path.name, content, subject))
    return records


class AsignaturaSeeder(BaseSeeder):
    """Add one academic demo dataset, preserving its JSON files and relations."""

    priority = 3  # User seeding and common dataset seeding run first.

    def run(self):
        # Validate all inputs before changing the database or writing any file.
        examples = load_example_subjects()

        existing = (
            AsignaturaDataset.query.join(AsignaturaDataset.ds_meta_data)
            .filter(DSMetaData.dataset_doi == SEED_DEMO_DOI)
            .first()
        )
        if existing is not None:
            return  # Idempotent: never create duplicate rows or files.

        owner = User.query.filter_by(email="user1@example.com").first()
        if owner is None:
            raise RuntimeError("Seed user1@example.com first (e.g. the auth user seeder)")

        metadata = DSMetaData(
            title=SEED_TITLE,
            description=(
                "Datos académicos de demostración basados en las fichas del "
                "Grado en Ingeniería Informática-Ingeniería del Software de la "
                "Universidad de Sevilla. DOI ficticio, sin publicación en Zenodo."
            ),
            publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
            dataset_doi=SEED_DEMO_DOI,
            tags="universidad de sevilla,asignaturas,ingeniería del software,demo",
        )
        dataset = AsignaturaDataset(
            user_id=owner.id, ds_meta_data=metadata, created_at=datetime.now(timezone.utc)
        )

        repo_root = Path(__file__).resolve().parents[3]
        workdir = Path(os.getenv("WORKING_DIR") or repo_root)
        created_files = []
        created_dir = None

        try:
            db.session.add(dataset)
            db.session.flush()  # Obtain dataset and metadata IDs.
            db.session.add(
                Author(
                    name="Universidad de Sevilla",
                    affiliation="Universidad de Sevilla",
                    ds_meta_data_id=metadata.id,
                )
            )

            destination = workdir / "uploads" / f"user_{owner.id}" / f"dataset_{dataset.id}"
            if not destination.exists():
                destination.mkdir(parents=True)
                created_dir = destination

            for filename, content, subject in examples:
                output = destination / filename
                if output.exists():
                    raise FileExistsError(f"Refusing to overwrite an existing file: {output}")
                output.write_bytes(content)
                created_files.append(output)

                file_record = AsignaturaFile(
                    name=filename,
                    checksum=hashlib.sha256(content).hexdigest(),
                    size=len(content),
                )
                dataset.asignatura_files.append(file_record)
                dataset.asignaturas.append(Asignatura(archivo=file_record, **subject))

            db.session.commit()
        except Exception:
            db.session.rollback()
            for path in created_files:
                path.unlink(missing_ok=True)
            if created_dir is not None and created_dir.exists():
                created_dir.rmdir()  # Only removes the new directory if empty.
            raise
