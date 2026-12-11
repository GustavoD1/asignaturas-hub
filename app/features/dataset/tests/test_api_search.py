"""Integration tests for the secured dataset search API."""

import pytest

from app import db
from app.features.api_keys.services import ApiKeyService
from app.features.asignatura.models import Asignatura, AsignaturaDataset, AsignaturaFile
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import (
    Author,
    DSMetaData,
    PublicationType,
    UVLDataset,
)
from app.features.explore.services import ExploreService
from app.features.featuremodel.models import (
    FeatureModel,
    FMMetaData,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.usefixtures("clean_database"),
]

SEARCH_URL = "/api/v1/search"


def _make_dataset(
    user_id,
    title,
    doi,
    model=UVLDataset,
):
    metadata = DSMetaData(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.NONE,
        dataset_doi=doi,
        authors=[
            Author(
                name="Search Author",
                affiliation="University",
            )
        ],
    )

    dataset = model(
        user_id=user_id,
        ds_meta_data=metadata,
    )

    db.session.add(dataset)
    db.session.flush()

    if model is UVLDataset:
        fm_metadata = FMMetaData(
            title=title,
            description=f"Model for {title}",
            uvl_filename="model.uvl",
            publication_type=PublicationType.NONE,
        )

        db.session.add(fm_metadata)
        db.session.flush()

        db.session.add(
            FeatureModel(
                data_set_id=dataset.id,
                fm_meta_data_id=fm_metadata.id,
            )
        )

    if model is AsignaturaDataset:
        stored_file = AsignaturaFile(
            name="1234567.json",
            checksum="a" * 64,
            size=2048,
        )
        subject = Asignatura(
            archivo=stored_file,
            codigo="1234567",
            nombre="Distributed Systems",
            curso=4,
            duracion="C1",
            creditos=6,
            tipo_formacion="OB",
            departamento="Computer Science",
            profesores=["Test Professor"],
            url_ficha="https://example.com/subjects/1234567",
        )
        dataset.asignatura_files.append(stored_file)
        dataset.asignaturas.append(subject)

    db.session.commit()

    return dataset


def _create_headers(user_id, name, scopes):
    key, plain_key = ApiKeyService().create_key(
        user_id=user_id,
        name=name,
        scopes=scopes,
    )

    return key.id, {"Authorization": f"Bearer {plain_key}"}


@pytest.fixture
def search_data(test_app, monkeypatch):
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
            email="search-owner@example.com",
            password="testpass",
        )

        consumer = UserRepository().create(
            email="search-consumer@example.com",
            password="testpass",
        )

        home = _make_dataset(
            owner.id,
            "Smart Home",
            "10.1234/home",
        )

        car = _make_dataset(
            owner.id,
            "Car Configurator",
            "10.1234/car",
        )

        draft = _make_dataset(
            consumer.id,
            "Home Draft",
            None,
        )

        empty_doi = _make_dataset(
            owner.id,
            "Home Empty DOI",
            "",
        )

        subjects = _make_dataset(
            owner.id,
            "Software Engineering",
            "10.1234/subjects",
            model=AsignaturaDataset,
        )

        key_id, headers = _create_headers(
            consumer.id,
            "Search API key",
            ["read:search"],
        )

        return {
            "app": test_app,
            "user_id": consumer.id,
            "key_id": key_id,
            "headers": headers,
            "home_id": home.id,
            "car_id": car.id,
            "draft_id": draft.id,
            "empty_doi_id": empty_doi.id,
            "subjects_id": subjects.id,
        }


def test_search_returns_matching_published_datasets(search_data):
    client = search_data["app"].test_client()

    response = client.get(
        SEARCH_URL,
        query_string={"q": "home"},
        headers=search_data["headers"],
    )

    assert response.status_code == 200

    items = response.get_json()["items"]

    assert [item["dataset_id"] for item in items] == [search_data["home_id"]]

    assert items[0]["name"] == "Smart Home"


def test_search_returns_empty_list_without_matches(search_data):
    client = search_data["app"].test_client()

    response = client.get(
        SEARCH_URL,
        query_string={"q": "nonexistent12345"},
        headers=search_data["headers"],
    )

    assert response.status_code == 200
    assert response.get_json() == {"items": []}


@pytest.mark.parametrize("query", [None, "", "   "])
def test_search_with_empty_query(search_data, query):
    client = search_data["app"].test_client()

    response = client.get(
        SEARCH_URL,
        query_string={} if query is None else {"q": query},
        headers=search_data["headers"],
    )

    assert response.status_code == 200

    ids = {item["dataset_id"] for item in response.get_json()["items"]}

    assert ids == {
        search_data["home_id"],
        search_data["car_id"],
        search_data["subjects_id"],
    }


def test_search_rejects_missing_api_key(search_data):
    client = search_data["app"].test_client()

    response = client.get(SEARCH_URL)

    assert response.status_code == 401
    assert "error" in response.get_json()


def test_search_rejects_invalid_api_key(search_data):
    client = search_data["app"].test_client()

    response = client.get(
        SEARCH_URL,
        headers={"Authorization": "Bearer ahk_invalid"},
    )

    assert response.status_code == 401
    assert "error" in response.get_json()


def test_search_rejects_revoked_api_key(search_data):
    app = search_data["app"]

    with app.app_context():
        assert ApiKeyService().revoke_key(
            search_data["user_id"],
            search_data["key_id"],
        )

    response = app.test_client().get(
        SEARCH_URL,
        headers=search_data["headers"],
    )

    assert response.status_code == 401
    assert "error" in response.get_json()


def test_search_rejects_insufficient_scope(search_data):
    app = search_data["app"]

    with app.app_context():
        _, headers = _create_headers(
            search_data["user_id"],
            "Dataset only",
            ["read:datasets"],
        )

    response = app.test_client().get(
        SEARCH_URL,
        headers=headers,
    )

    assert response.status_code == 403
    assert "error" in response.get_json()


def test_search_only_key_cannot_access_dataset_list(search_data):
    response = (
        search_data["app"]
        .test_client()
        .get(
            "/api/v1/datasets/",
            headers=search_data["headers"],
        )
    )

    assert response.status_code == 403


def test_search_enforces_rate_limit(search_data, monkeypatch):
    app = search_data["app"]

    monkeypatch.setitem(
        app.config,
        "API_KEY_RATE_LIMIT_MAX_REQUESTS",
        2,
    )

    client = app.test_client()

    for _ in range(2):
        response = client.get(
            SEARCH_URL,
            headers=search_data["headers"],
        )
        assert response.status_code == 200

    response = client.get(
        SEARCH_URL,
        headers=search_data["headers"],
    )

    assert response.status_code == 429
    assert "error" in response.get_json()
    assert 1 <= int(response.headers["Retry-After"]) <= 60


def test_search_and_dataset_endpoints_share_quota(
    search_data,
    monkeypatch,
):
    app = search_data["app"]

    monkeypatch.setitem(
        app.config,
        "API_KEY_RATE_LIMIT_MAX_REQUESTS",
        2,
    )

    with app.app_context():
        _, headers = _create_headers(
            search_data["user_id"],
            "Combined scopes",
            ["read:datasets", "read:search"],
        )

    client = app.test_client()

    first = client.get(
        SEARCH_URL,
        headers=headers,
    )

    second = client.get(
        "/api/v1/datasets/",
        headers=headers,
    )

    blocked = client.get(
        SEARCH_URL,
        headers=headers,
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert blocked.status_code == 429


def test_search_reuses_shared_service_and_preserves_order(
    search_data,
    monkeypatch,
):
    calls = []

    def fake_filter(self, query="", **kwargs):
        calls.append(query)

        return [
            db.session.get(
                AsignaturaDataset,
                search_data["subjects_id"],
            ),
            db.session.get(
                UVLDataset,
                search_data["car_id"],
            ),
            db.session.get(
                UVLDataset,
                search_data["draft_id"],
            ),
            db.session.get(
                UVLDataset,
                search_data["home_id"],
            ),
            db.session.get(
                UVLDataset,
                search_data["empty_doi_id"],
            ),
        ]

    monkeypatch.setattr(
        ExploreService,
        "filter",
        fake_filter,
    )

    response = (
        search_data["app"]
        .test_client()
        .get(
            SEARCH_URL,
            query_string={"q": "  engineering  "},
            headers=search_data["headers"],
        )
    )

    assert response.status_code == 200
    assert calls == ["engineering"]

    assert [item["dataset_id"] for item in response.get_json()["items"]] == [
        search_data["subjects_id"],
        search_data["car_id"],
        search_data["home_id"],
    ]


@pytest.mark.parametrize("query", ["1234567", "Distributed Systems", "Computer Science"])
def test_search_returns_real_subject_dataset(search_data, query):
    response = (
        search_data["app"]
        .test_client()
        .get(
            SEARCH_URL,
            query_string={"q": query},
            headers=search_data["headers"],
        )
    )

    assert response.status_code == 200
    items = response.get_json()["items"]
    assert [item["dataset_id"] for item in items] == [search_data["subjects_id"]]
    assert items[0]["name"] == "Software Engineering"
    assert items[0]["doi"].endswith("/doi/10.1234/subjects")
    assert len(items[0]["files"]) == 1
    assert items[0]["files"][0]["file_name"] == "1234567.json"
    assert items[0]["files"][0]["size"] == "2.0 KB"
