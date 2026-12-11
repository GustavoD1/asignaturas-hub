"""HTTP integration tests for explore via the Flask test client."""

from datetime import datetime
from urllib.parse import urlsplit

import pytest

from app import db
from app.features.asignatura.models import (
    Asignatura,
    AsignaturaDataset,
    AsignaturaFile,
)
from app.features.auth.models import User
from app.features.dataset.models import Author, DataSet, DSMetaData, PublicationType
from app.features.featuremodel.models import FeatureModel, FMMetaData

pytestmark = pytest.mark.integration


def _owner():
    user = User.query.filter_by(email="owner@example.com").first()
    if user is None:
        user = User(email="owner@example.com")
        user.set_password("ownerpass")
        db.session.add(user)
        db.session.flush()
    return user


def _make_dataset(title, description, author_name, tags, created_at, publication_type):
    ds_meta_data = DSMetaData(
        title=title,
        description=description,
        publication_type=publication_type,
        dataset_doi="10.1234/default",
        tags=tags,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(Author(name=author_name, affiliation="Some University", ds_meta_data_id=ds_meta_data.id))
    dataset = DataSet(user_id=_owner().id, ds_meta_data_id=ds_meta_data.id, created_at=created_at)
    fm_meta_data = FMMetaData(
        uvl_filename=f"{title.lower().replace(' ', '_')}.uvl",
        title=title,
        description=description,
        publication_type=publication_type,
        tags=tags,
    )
    db.session.add_all([dataset, fm_meta_data])
    db.session.flush()
    db.session.add(FeatureModel(data_set_id=dataset.id, fm_meta_data_id=fm_meta_data.id))
    db.session.commit()
    return dataset


def _seed_corpus(test_app):
    with test_app.app_context():
        _make_dataset(
            "Smart Home",
            "home automation product line",
            "Alice Doe",
            "iot,home",
            datetime(2024, 1, 1),
            PublicationType.JOURNAL_ARTICLE,
        )
        _make_dataset(
            "Car Configurator",
            "vehicle variability",
            "Bob Roe",
            "automotive",
            datetime(2024, 2, 1),
            PublicationType.BOOK,
        )
        _make_dataset(
            "Home Banking",
            "finance product line",
            "Carol Poe",
            "finance",
            datetime(2024, 3, 1),
            PublicationType.JOURNAL_ARTICLE,
        )


def test_explore_page_renders_the_search_form(test_client):
    response = test_client.get("/explore")
    assert response.status_code == 200
    assert b"<b>Explore</b>" in response.data
    assert b'name="query"' in response.data
    assert b'name="publication_type"' in response.data


@pytest.mark.parametrize("endpoint", [None, "http://127.0.0.1:1"], ids=["disabled", "unreachable"])
def test_sql_search_without_an_available_elasticsearch(test_app, test_client, monkeypatch, endpoint):
    monkeypatch.setitem(test_app.config, "ELASTICSEARCH_URL", endpoint)
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"query": "alice"})
    assert response.status_code == 200
    payload = response.get_json()
    assert [dataset["title"] for dataset in payload] == ["Smart Home"]
    assert [author["name"] for author in payload[0]["authors"]] == ["Alice Doe"]
    assert payload[0]["tags"] == ["iot", "home"]


def test_search_with_an_empty_payload_returns_every_dataset_newest_first(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={})
    assert response.status_code == 200
    assert [dataset["title"] for dataset in response.get_json()] == [
        "Home Banking",
        "Car Configurator",
        "Smart Home",
    ]


def test_search_honours_sorting_and_publication_type(test_app, test_client):
    _seed_corpus(test_app)

    oldest = test_client.post("/explore", json={"query": "home", "sorting": "oldest"})
    assert [dataset["title"] for dataset in oldest.get_json()] == ["Smart Home", "Home Banking"]

    books = test_client.post("/explore", json={"query": "", "publication_type": "book"})
    assert [dataset["title"] for dataset in books.get_json()] == ["Car Configurator"]


def test_search_returns_an_empty_list_when_nothing_matches(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"query": "nothingmatchesthis"})
    assert response.status_code == 200
    assert response.get_json() == []


def test_search_without_a_json_body_behaves_like_an_unfiltered_search(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore")
    assert response.status_code == 200
    assert [dataset["title"] for dataset in response.get_json()] == [
        "Home Banking",
        "Car Configurator",
        "Smart Home",
    ]


def test_search_returns_published_asignatura_dataset(
    test_app,
    test_client,
):
    with test_app.app_context():
        metadata = DSMetaData(
            title="Software Subjects",
            description="Academic software engineering subjects",
            publication_type=PublicationType.JOURNAL_ARTICLE,
            dataset_doi="10.1234/test-asignatura",
            tags="software,education",
        )

        dataset = AsignaturaDataset(
            user_id=_owner().id,
            ds_meta_data=metadata,
            created_at=datetime(2024, 6, 1),
        )

        stored_file = AsignaturaFile(
            name="1234567.json",
            checksum="a" * 64,
            size=256,
        )

        subject = Asignatura(
            archivo=stored_file,
            codigo="1234567",
            nombre="Software Engineering",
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

        db.session.add(dataset)
        db.session.commit()

        dataset_id = dataset.id

    response = test_client.post(
        "/explore",
        json={"query": "Software"},
    )

    assert response.status_code == 200

    payload = response.get_json()

    assert len(payload) == 1
    assert payload[0]["id"] == dataset_id
    assert payload[0]["title"] == "Software Subjects"
    assert payload[0]["description"] == ("Academic software engineering subjects")
    assert payload[0]["tags"] == ["software", "education"]
    assert payload[0]["dataset_type"] == "asignatura"

    assert payload[0]["publication_type"] == "Journal Article"

    assert payload[0]["files_count"] == 1

    assert payload[0]["total_size_in_bytes"] == 256

    # Published subject datasets have a public detail page.
    assert payload[0]["url"].endswith("/doi/10.1234/test-asignatura/")

    download_path = f"/asignatura/download/{dataset_id}"
    assert payload[0]["download"] == download_path

    # Follow the public detail link returned by Explore.
    detail_path = urlsplit(payload[0]["url"]).path
    detail_response = test_client.get(detail_path)

    assert detail_response.status_code == 200

    # Shared dataset metadata.
    assert b"Software Subjects" in detail_response.data
    assert b"Academic software engineering subjects" in detail_response.data

    # Asignatura-specific academic information.
    assert b"Subjects" in detail_response.data
    assert b"1234567" in detail_response.data
    assert b"Software Engineering" in detail_response.data
    assert b"Computer Science" in detail_response.data
    assert b"Test Professor" in detail_response.data

    # UVL-specific controls should not appear.
    assert b"Syntax check" not in detail_response.data

    # The public detail page exposes the same download link as Explore.
    assert f'href="{download_path}"'.encode() in detail_response.data

    # The public DOI must appear in the shared metadata.
    assert b"/doi/10.1234/test-asignatura/" in detail_response.data

    # The shared DOI copy button must be present exactly once.
    assert detail_response.data.count(b'id="dataset_public_url"') == 1
