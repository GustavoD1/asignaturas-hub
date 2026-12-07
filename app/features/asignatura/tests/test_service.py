from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from app.features.asignatura.services import AsignaturaService

pytestmark = pytest.mark.unit


@pytest.fixture
def dataset_with_files(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    folder = tmp_path / "uploads" / "user_7" / "dataset_42"
    folder.mkdir(parents=True)

    def create_dataset(files):
        stored_files = []
        for name, content in files.items():
            (folder / name).write_bytes(content)
            stored_files.append(SimpleNamespace(name=name))

        return SimpleNamespace(
            id=42,
            user_id=7,
            files=lambda: stored_files,
        )

    return create_dataset


def test_build_download_archive_preserves_visible_names_and_contents(dataset_with_files):
    stored_name = "6de750f134a04c85b3906084abbdc62a_fp.json"
    original_content = '{"codigo": "0050006", "nombre": "Programación"}\n'.encode("utf-8")
    dataset = dataset_with_files({stored_name: original_content})

    with AsignaturaService().build_download_archive(dataset) as archive:
        with ZipFile(archive) as zip_file:
            assert zip_file.namelist() == ["fp.json"]
            assert zip_file.read("fp.json") == original_content


def test_build_download_archive_disambiguates_duplicate_names(dataset_with_files):
    first_content = b'{"codigo": "2050006"}'
    second_content = b'{"codigo": "2050007"}'
    dataset = dataset_with_files(
        {
            "11111111111111111111111111111111_fp.json": first_content,
            "22222222222222222222222222222222_fp.json": second_content,
        }
    )

    with AsignaturaService().build_download_archive(dataset) as archive:
        with ZipFile(archive) as zip_file:
            assert zip_file.namelist() == ["fp.json", "fp (1).json"]
            assert zip_file.read("fp.json") == first_content
            assert zip_file.read("fp (1).json") == second_content
