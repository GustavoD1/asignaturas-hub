"""Unit tests for the shared REST dataset serializer."""

from datetime import datetime
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.features.dataset.api import serialize_dataset

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("with_files", [False, True])
def test_serialize_dataset_preserves_public_fields(monkeypatch, with_files):
    files = [SimpleNamespace(id=9, name="example.json", size=2048)] if with_files else []
    dataset = SimpleNamespace(
        id=7,
        created_at=datetime(2026, 12, 1, 10, 30, 45),
        name=lambda: "Example dataset",
        files=lambda: files,
    )
    doi = "http://localhost/doi/10.1234/example"
    doi_service = Mock()
    doi_service.get_uvlhub_doi.return_value = doi
    monkeypatch.setattr(import_module("app.features.dataset.api"), "DataSetService", lambda: doi_service)

    result = serialize_dataset(dataset)

    assert result == {
        "dataset_id": 7,
        "created": "2026-12-01T10:30:45",
        "name": "Example dataset",
        "doi": doi,
        "files": [{"file_id": 9, "file_name": "example.json", "size": "2.0 KB"}] if with_files else [],
    }
    doi_service.get_uvlhub_doi.assert_called_once_with(dataset)
