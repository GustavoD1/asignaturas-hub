"""Unit tests for dataset — pure logic, no app context and no database.

The helpers under test are either module-level functions or methods that only
read attributes off ``self``, so they are exercised against lightweight stubs
instead of persisted rows.
"""

import hashlib
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from app.features.dataset.forms import DataSetForm
from app.features.dataset.models import DataSet, PublicationType
from app.features.dataset.services import DataSetService, SizeService, calculate_checksum_and_size

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "size, expected",
    [
        (0, "0 bytes"),
        (512, "512 bytes"),
        (1023, "1023 bytes"),
        (1024, "1.0 KB"),
        (1536, "1.5 KB"),
        (1024**2, "1.0 MB"),
        (5 * 1024**2, "5.0 MB"),
        (1024**3, "1.0 GB"),
    ],
)
def test_get_human_readable_size_picks_the_right_unit(size, expected):
    assert SizeService().get_human_readable_size(size) == expected


def test_calculate_checksum_and_size_matches_file_contents(tmp_path):
    content = b"features\n\tRoot\n"
    uvl = tmp_path / "model.uvl"
    uvl.write_bytes(content)

    checksum, size = calculate_checksum_and_size(str(uvl))

    assert checksum == hashlib.md5(content).hexdigest()
    assert size == len(content)


def test_convert_publication_type_maps_enum_value_to_name():
    assert DataSetForm.convert_publication_type(None, "article") == "JOURNAL_ARTICLE"
    assert DataSetForm.convert_publication_type(None, "datamanagementplan") == "DATA_MANAGEMENT_PLAN"


def test_convert_publication_type_falls_back_to_none_for_unknown_values():
    assert DataSetForm.convert_publication_type(None, "not-a-publication-type") == "NONE"


def test_get_cleaned_publication_type_humanises_the_enum_name():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(publication_type=PublicationType.DATA_MANAGEMENT_PLAN))

    assert DataSet.get_cleaned_publication_type(dataset) == "Data Management Plan"


def test_get_zenodo_url_is_none_without_a_dataset_doi():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(deposition_id=42, dataset_doi=None))

    assert DataSet.get_zenodo_url(dataset) is None


def test_get_zenodo_url_is_none_without_a_deposition_id():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(deposition_id=None, dataset_doi="10.1234/dataset1"))

    assert DataSet.get_zenodo_url(dataset) is None


@pytest.mark.parametrize(
    "published_api_url, active_api_url, expected_url",
    [
        (
            "https://sandbox.zenodo.org/api/deposit/depositions",
            "http://fakenodo:5000/api/deposit/depositions",
            "https://sandbox.zenodo.org/records/42",
        ),
        (
            "http://fakenodo:5000/api/deposit/depositions",
            "https://zenodo.org/api/deposit/depositions",
            "/fakenodo/records/42",
        ),
        (
            "https://zenodo.org/api/deposit/depositions",
            "https://sandbox.zenodo.org/api/deposit/depositions",
            "https://zenodo.org/records/42",
        ),
    ],
)
def test_get_zenodo_url_keeps_the_publishing_destination(
    monkeypatch, published_api_url, active_api_url, expected_url
):
    monkeypatch.setenv("ZENODO_API_URL", active_api_url)
    dataset = SimpleNamespace(
        ds_meta_data=SimpleNamespace(
            deposition_id=42,
            dataset_doi="10.1234/dataset1",
            zenodo_api_url=published_api_url,
        )
    )

    assert DataSet.get_zenodo_url(dataset) == expected_url


def test_get_zenodo_url_omits_legacy_record_with_unknown_origin(monkeypatch):
    monkeypatch.setenv("ZENODO_API_URL", "http://fakenodo:5000/api/deposit/depositions")
    dataset = SimpleNamespace(
        ds_meta_data=SimpleNamespace(
            deposition_id=42,
            dataset_doi="10.1234/dataset1",
            zenodo_api_url=None,
        )
    )

    assert DataSet.get_zenodo_url(dataset) is None


def test_files_and_sizes_are_aggregated_across_feature_models():
    files = [SimpleNamespace(size=100), SimpleNamespace(size=200), SimpleNamespace(size=724)]
    dataset = SimpleNamespace(files=lambda: files)

    assert DataSet.get_files_count(dataset) == 3
    assert DataSet.get_file_total_size(dataset) == 1024
    assert len(dataset.files()) == 3


def test_publication_type_none_is_the_documented_default_value():
    assert PublicationType.NONE.value == "none"
    assert PublicationType("article") is PublicationType.JOURNAL_ARTICLE


def test_upload_dataset_publishes_when_deposition_response_contains_only_an_id(monkeypatch, tmp_path):
    feature_model = SimpleNamespace()
    dataset = SimpleNamespace(ds_meta_data_id=7, feature_models=[feature_model])
    form = SimpleNamespace()
    user = SimpleNamespace(temp_folder=lambda: str(tmp_path / "uploads"))

    service = Mock(spec=DataSetService)
    service.create_from_form.return_value = dataset

    api_url = "http://fakenodo:5000/api/deposit/depositions"
    zenodo = Mock(ZENODO_API_URL=api_url)
    zenodo.create_new_deposition.return_value = {"id": 42}
    doi = "10.0000/fakenodo.42"
    zenodo.get_doi.return_value = doi
    monkeypatch.setattr("app.features.zenodo.services.ZenodoService", lambda: zenodo)

    result = DataSetService.upload_dataset(service, form, user)

    assert result["status"] == "ok"
    assert zenodo.mock_calls == [
        call.create_new_deposition(dataset),
        call.upload_file(dataset, 42, feature_model),
        call.publish_deposition(42),
        call.get_doi(42),
    ]
    assert service.update_dsmetadata.call_args_list == [
        call(7, deposition_id=42, zenodo_api_url=api_url),
        call(7, dataset_doi=doi),
    ]
