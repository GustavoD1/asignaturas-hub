import os

from elasticsearch import Elasticsearch
from flask import current_app

_TEXT = {"type": "text", "analyzer": "dataset_text"}
_KEYWORD = {"type": "keyword"}
_FACET_TEXT = {**_TEXT, "fields": {"keyword": _KEYWORD}}

DATASET_INDEX_SETTINGS = {
    "number_of_replicas": 0,
    "analysis": {
        "analyzer": {
            "dataset_text": {
                "tokenizer": "standard",
                "filter": ["lowercase", "asciifolding"],
            }
        }
    },
}
DATASET_INDEX_MAPPING = {
    "dynamic": "strict",
    "properties": {
        "dataset_id": {"type": "long"},
        "dataset_type": _KEYWORD,
        "title": _TEXT,
        "description": _TEXT,
        "authors": {"properties": {"name": _FACET_TEXT, "affiliation": _TEXT, "orcid": _TEXT}},
        "tags": _FACET_TEXT,
        "publication_type": _KEYWORD,
        "created_at": {"type": "date"},
        "feature_models": {
            "properties": {
                "filename": _TEXT,
                "title": _TEXT,
                "description": _TEXT,
                "publication_doi": _TEXT,
                "tags": _TEXT,
            }
        },
        "subjects": {"properties": {"code": _TEXT, "name": _TEXT, "department": _TEXT}},
        "files": {"properties": {"name": _TEXT, "text": _TEXT}},
    },
}


def create_search_client() -> Elasticsearch | None:
    """Create a client only when a search endpoint is configured."""
    url = current_app.config.get("ELASTICSEARCH_URL")
    if not url:
        return None
    return Elasticsearch(url, api_key=os.getenv("ELASTICSEARCH_API_KEY") or None)


def create_dataset_index(client: Elasticsearch, index: str) -> None:
    client.indices.create(index=index, mappings=DATASET_INDEX_MAPPING, settings=DATASET_INDEX_SETTINGS)


def write_dataset_document(client: Elasticsearch, index: str, document: dict, *, refresh: bool = False) -> None:
    client.index(index=index, id=str(document["dataset_id"]), document=document, refresh=refresh)
