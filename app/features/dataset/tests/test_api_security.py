"""Integration tests for the secured dataset REST API."""

import pytest

from app import db
from app.features.api_keys.services import ApiKeyService
from app.features.asignatura.models import (
    AsignaturaDataset,
    AsignaturaFile,
)
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import (
    DSMetaData,
    PublicationType,
    UVLDataset,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.usefixtures("clean_database"),
]

DATASETS_URL = "/api/v1/datasets/"


@pytest.fixture
def api_data(test_app, monkeypatch):
    monkeypatch.setitem(
        test_app.config,
        "API_KEY_RATE_LIMIT_MAX_REQUESTS",
        100,
    )

    monkeypatch.setitem(
        test_app.config,
        "API_KEY_RATE_LIMIT_WINDOW_SECONDS",
        60,
    )

    with test_app.app_context():
        owner = UserRepository().create(
            email="dataset-owner@example.com",
            password="testpass",
        )

        consumer = UserRepository().create(
            email="api-consumer@example.com",
            password="testpass",
        )

        published = UVLDataset(
            user_id=owner.id,
            ds_meta_data=DSMetaData(
                title="Published UVL",
                description="Published dataset",
                publication_type=PublicationType.NONE,
                dataset_doi="10.1234/uvl",
            ),
        )

        subjects = AsignaturaDataset(
            user_id=owner.id,
            ds_meta_data=DSMetaData(
                title="Published subjects",
                description="Published subjects dataset",
                publication_type=PublicationType.NONE,
                dataset_doi="10.1234/subjects",
            ),
        )

        draft = UVLDataset(
            user_id=consumer.id,
            ds_meta_data=DSMetaData(
                title="Private draft",
                description="Unpublished dataset",
                publication_type=PublicationType.NONE,
            ),
        )

        db.session.add_all([published, subjects, draft])
        db.session.flush()

        subject_file = AsignaturaFile(
            dataset_id=subjects.id,
            name="subject.json",
            checksum="deadbeef",
            size=2048,
        )

        db.session.add(subject_file)
        db.session.commit()

        key, plain_key = ApiKeyService().create_key(
            user_id=consumer.id,
            name="Dataset API key",
            scopes=["read:datasets"],
        )

        return {
            "app": test_app,
            "user_id": consumer.id,
            "key_id": key.id,
            "headers": {"Authorization": f"Bearer {plain_key}"},
            "published_id": published.id,
            "subjects_id": subjects.id,
            "subject_file_id": subject_file.id,
            "draft_id": draft.id,
        }


@pytest.mark.parametrize(
    "endpoint",
    [DATASETS_URL, "/api/v1/datasets/1"],
)
def test_api_rejects_missing_key(api_data, endpoint):
    client = api_data["app"].test_client()

    response = client.get(endpoint)

    assert response.status_code == 401
    assert "error" in response.get_json()


@pytest.mark.parametrize(
    "endpoint",
    [DATASETS_URL, "/api/v1/datasets/1"],
)
def test_api_rejects_invalid_key(api_data, endpoint):
    client = api_data["app"].test_client()

    response = client.get(
        endpoint,
        headers={"Authorization": "Bearer ahk_invalid"},
    )

    assert response.status_code == 401
    assert "error" in response.get_json()


def test_api_rejects_revoked_key(api_data):
    app = api_data["app"]

    with app.app_context():
        assert ApiKeyService().revoke_key(
            api_data["user_id"],
            api_data["key_id"],
        )

    client = app.test_client()

    for endpoint in (
        DATASETS_URL,
        f"/api/v1/datasets/{api_data['published_id']}",
    ):
        response = client.get(
            endpoint,
            headers=api_data["headers"],
        )

        assert response.status_code == 401
        assert "error" in response.get_json()


def test_api_rejects_insufficient_scope(api_data):
    app = api_data["app"]

    with app.app_context():
        _, plain_key = ApiKeyService().create_key(
            user_id=api_data["user_id"],
            name="Search only",
            scopes=["read:search"],
        )

    client = app.test_client()

    for endpoint in (
        DATASETS_URL,
        f"/api/v1/datasets/{api_data['published_id']}",
    ):
        response = client.get(
            endpoint,
            headers={"Authorization": f"Bearer {plain_key}"},
        )

        assert response.status_code == 403
        assert "error" in response.get_json()


def test_api_lists_published_datasets_of_all_types(api_data):
    client = api_data["app"].test_client()

    response = client.get(
        DATASETS_URL,
        headers=api_data["headers"],
    )

    assert response.status_code == 200

    items = response.get_json()["items"]

    assert {item["dataset_id"] for item in items} == {
        api_data["published_id"],
        api_data["subjects_id"],
    }


def test_api_serializes_subject_dataset_files(api_data):
    client = api_data["app"].test_client()

    response = client.get(
        f"/api/v1/datasets/{api_data['subjects_id']}",
        headers=api_data["headers"],
    )

    assert response.status_code == 200

    payload = response.get_json()

    assert payload["name"] == "Published subjects"
    assert payload["doi"].endswith("/doi/10.1234/subjects")

    assert payload["files"] == [
        {
            "file_id": api_data["subject_file_id"],
            "file_name": "subject.json",
            "size": "2.0 KB",
        }
    ]


def test_api_cannot_access_own_unpublished_dataset(api_data):
    client = api_data["app"].test_client()

    response = client.get(
        f"/api/v1/datasets/{api_data['draft_id']}",
        headers=api_data["headers"],
    )

    assert response.status_code == 404


def test_api_enforces_shared_rate_limit(api_data, monkeypatch):
    app = api_data["app"]

    monkeypatch.setitem(
        app.config,
        "API_KEY_RATE_LIMIT_MAX_REQUESTS",
        2,
    )

    client = app.test_client()

    first = client.get(
        DATASETS_URL,
        headers=api_data["headers"],
    )

    second = client.get(
        f"/api/v1/datasets/{api_data['published_id']}",
        headers=api_data["headers"],
    )

    blocked = client.get(
        DATASETS_URL,
        headers=api_data["headers"],
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert blocked.status_code == 429
    assert "error" in blocked.get_json()
    assert 1 <= int(blocked.headers["Retry-After"]) <= 60


def test_api_keys_have_independent_quotas(api_data, monkeypatch):
    app = api_data["app"]

    monkeypatch.setitem(
        app.config,
        "API_KEY_RATE_LIMIT_MAX_REQUESTS",
        1,
    )

    with app.app_context():
        _, second_key = ApiKeyService().create_key(
            user_id=api_data["user_id"],
            name="Independent key",
            scopes=["read:datasets"],
        )

    client = app.test_client()

    first = client.get(
        DATASETS_URL,
        headers=api_data["headers"],
    )

    blocked = client.get(
        DATASETS_URL,
        headers=api_data["headers"],
    )

    independent = client.get(
        DATASETS_URL,
        headers={"Authorization": f"Bearer {second_key}"},
    )

    assert first.status_code == 200
    assert blocked.status_code == 429
    assert independent.status_code == 200


@pytest.mark.parametrize(
    "method",
    ["POST", "PUT", "PATCH", "DELETE"],
)
def test_api_rejects_write_operations(api_data, method):
    client = api_data["app"].test_client()

    endpoint = DATASETS_URL if method == "POST" else f"/api/v1/datasets/{api_data['published_id']}"

    response = client.open(
        endpoint,
        method=method,
        headers=api_data["headers"],
        json={},
    )

    assert response.status_code == 405
