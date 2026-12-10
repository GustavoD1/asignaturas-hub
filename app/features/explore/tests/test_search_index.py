from unittest.mock import Mock, patch

import pytest
from flask import Flask

from app.features.explore.search_index import (
    DATASET_INDEX_MAPPING,
    DATASET_INDEX_SETTINGS,
    create_dataset_index,
    create_search_client,
    write_dataset_document,
)

pytestmark = pytest.mark.unit


def test_search_client_uses_optional_endpoint_and_api_key(monkeypatch):
    app = Flask(__name__)
    monkeypatch.setenv("ELASTICSEARCH_API_KEY", "fake-index-key")
    with app.app_context(), patch("app.features.explore.search_index.Elasticsearch") as client:
        assert create_search_client() is None
        client.assert_not_called()

        app.config["ELASTICSEARCH_URL"] = "http://elasticsearch:9200"
        assert create_search_client() is client.return_value
        client.assert_called_once_with("http://elasticsearch:9200", api_key="fake-index-key")


def test_create_search_index_applies_explicit_full_text_and_facet_mapping():
    client = Mock()

    create_dataset_index(client, "datasets-for-test")

    client.indices.create.assert_called_once_with(
        index="datasets-for-test", mappings=DATASET_INDEX_MAPPING, settings=DATASET_INDEX_SETTINGS
    )
    fields = DATASET_INDEX_MAPPING["properties"]
    assert DATASET_INDEX_MAPPING["dynamic"] == "strict"
    assert fields["title"]["type"] == fields["description"]["type"] == "text"
    assert fields["files"]["properties"]["text"]["type"] == "text"
    assert fields["authors"]["properties"]["name"]["fields"]["keyword"]["type"] == "keyword"
    assert fields["tags"]["fields"]["keyword"]["type"] == "keyword"
    assert fields["publication_type"]["type"] == "keyword"
    assert fields["created_at"]["type"] == "date"


def test_writing_a_document_uses_the_same_elasticsearch_id_on_retry():
    client = Mock()

    write_dataset_document(client, "datasets-for-test", {"dataset_id": 42, "title": "Original"})
    write_dataset_document(client, "datasets-for-test", {"dataset_id": 42, "title": "Updated"})

    assert [call.kwargs["id"] for call in client.index.call_args_list] == ["42", "42"]
    assert client.index.call_args.kwargs["document"]["title"] == "Updated"
