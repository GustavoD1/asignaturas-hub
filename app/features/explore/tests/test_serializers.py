from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from app.features.asignatura.models import AsignaturaDataset
from app.features.dataset.models import UVLDataset
from app.features.explore.serializers import serialize_explore_dataset

pytestmark = pytest.mark.unit


def _make_asignatura_stub(doi="10.1234/test-asignatura"):
    """Build an isolated AsignaturaDataset stub without a database."""

    metadata = Mock()

    metadata.title = "Software Subjects"
    metadata.description = "Academic subjects"
    metadata.dataset_doi = doi
    metadata.publication_doi = None
    metadata.tags = "software,education"
    metadata.authors = []

    dataset = Mock(spec=AsignaturaDataset)

    dataset.id = 1
    dataset.ds_meta_data = metadata
    dataset.created_at = datetime(2026, 1, 1)

    dataset.get_cleaned_publication_type.return_value = "Journal Article"
    dataset.get_zenodo_url.return_value = None
    dataset.get_files_count.return_value = 0
    dataset.get_file_total_size.return_value = 0
    dataset.get_file_total_size_for_human.return_value = "0 B"

    return dataset


def test_uvl_dataset_uses_its_existing_serializer():
    """UVL datasets must retain their existing serialization."""

    dataset = Mock(spec=UVLDataset)
    expected_result = {"id": 1, "title": "UVL dataset"}

    dataset.to_dict.return_value = expected_result

    result = serialize_explore_dataset(dataset)

    assert result == expected_result


def test_published_asignatura_generates_public_detail_url():
    """Published subject datasets must expose their detail URL."""

    dataset = _make_asignatura_stub()

    expected_url = "https://example.com/doi/10.1234/test-asignatura/"

    with patch(
        "app.features.explore.serializers.url_for",
        side_effect=[expected_url, "/asignatura/download/1"],
    ):
        result = serialize_explore_dataset(dataset)

    assert result["url"] == expected_url


@pytest.mark.parametrize("doi", [None, ""])
def test_unpublished_asignatura_has_no_public_detail_url(doi):
    """Subject datasets without a DOI must not expose a public URL."""

    dataset = _make_asignatura_stub(doi=doi)

    with patch("app.features.explore.serializers.url_for") as mock_url_for:
        result = serialize_explore_dataset(dataset)

    assert result["url"] is None
    assert result["download"] is None
    mock_url_for.assert_not_called()


def test_published_asignatura_exposes_public_download():
    """Explore exposes the download route for published subject datasets."""

    dataset = _make_asignatura_stub()

    with patch(
        "app.features.explore.serializers.url_for",
        side_effect=["https://example.com/doi/10.1234/test-asignatura/", "/asignatura/download/1"],
    ) as mock_url_for:
        result = serialize_explore_dataset(dataset)

    assert result["download"] == "/asignatura/download/1"
    mock_url_for.assert_called_with("asignatura.download_dataset", dataset_id=1)


def test_unsupported_dataset_type_raises_type_error():
    """Unsupported dataset types must be rejected explicitly."""

    unsupported_dataset = object()

    with pytest.raises(TypeError):
        serialize_explore_dataset(unsupported_dataset)
