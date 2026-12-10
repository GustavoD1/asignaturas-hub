"""Single-purpose offline unit checks and database integration checks for the examples."""

import hashlib
import json

import pytest

from app import db
from app.features.asignatura.models import AsignaturaDataset
from app.features.asignatura.seeders import (
    EXAMPLES_DIR,
    EXPECTED_SUBJECTS,
    SEED_DEMO_DOI,
    AsignaturaSeeder,
    load_example_subjects,
)
from app.features.asignatura.validators import validate_asignatura_json
from app.features.auth.models import User
from app.features.dataset.models import DSMetaData

EXAMPLE_FILES = sorted(EXAMPLES_DIR.glob("*.json"))


@pytest.mark.unit
def test_exactly_47_example_files_exist():
    assert len(EXAMPLE_FILES) == EXPECTED_SUBJECTS


@pytest.mark.unit
@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda path: path.stem)
def test_each_example_is_valid_json(path):
    # One validation behaviour per subject; no DB or network.
    validate_asignatura_json(path.read_bytes())


@pytest.mark.unit
@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda path: path.stem)
def test_each_json_code_matches_its_filename(path):
    assert json.loads(path.read_text(encoding="utf-8"))["codigo"] == path.stem


@pytest.mark.unit
def test_example_codes_are_unique():
    codes = [json.loads(p.read_text(encoding="utf-8"))["codigo"] for p in EXAMPLE_FILES]
    assert len(set(codes)) == len(codes)


@pytest.mark.unit
def test_reader_rejects_an_empty_directory(tmp_path):
    with pytest.raises(ValueError, match="Expected 47"):
        load_example_subjects(tmp_path)


def _create_seed_owner():
    owner = User(email="user1@example.com")
    owner.set_password("testing-password")
    db.session.add(owner)
    db.session.commit()
    return owner


@pytest.mark.integration
def test_seeder_creates_one_dataset_with_all_subjects(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        _create_seed_owner()
        AsignaturaSeeder().run()
        dataset = (
            AsignaturaDataset.query.join(AsignaturaDataset.ds_meta_data)
            .filter(DSMetaData.dataset_doi == SEED_DEMO_DOI)
            .one()
        )
        assert len(dataset.asignaturas) == EXPECTED_SUBJECTS


@pytest.mark.integration
def test_seeder_is_idempotent(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        _create_seed_owner()
        seeder = AsignaturaSeeder()
        seeder.run()
        seeder.run()
        count = (
            AsignaturaDataset.query.join(AsignaturaDataset.ds_meta_data)
            .filter(DSMetaData.dataset_doi == SEED_DEMO_DOI)
            .count()
        )
        assert count == 1


@pytest.mark.integration
def test_seeder_creates_matching_json_files(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _create_seed_owner()
        AsignaturaSeeder().run()
        dataset = (
            AsignaturaDataset.query.join(AsignaturaDataset.ds_meta_data)
            .filter(DSMetaData.dataset_doi == SEED_DEMO_DOI)
            .one()
        )
        files = list((tmp_path / "uploads" / f"user_{owner.id}" / f"dataset_{dataset.id}").glob("*.json"))
        assert len(files) == EXPECTED_SUBJECTS


@pytest.mark.integration
def test_seeder_stores_correct_checksum(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _create_seed_owner()
        AsignaturaSeeder().run()
        dataset = (
            AsignaturaDataset.query.join(AsignaturaDataset.ds_meta_data)
            .filter(DSMetaData.dataset_doi == SEED_DEMO_DOI)
            .one()
        )
        file_record = dataset.asignatura_files[0]
        data = (tmp_path / "uploads" / f"user_{owner.id}" / f"dataset_{dataset.id}" / file_record.name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == file_record.checksum
