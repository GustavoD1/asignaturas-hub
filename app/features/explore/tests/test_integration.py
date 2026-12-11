"""HTTP integration tests for explore via the Flask test client."""

import os
from datetime import datetime
from unittest.mock import MagicMock
from urllib.parse import urlsplit

import pytest
from sqlalchemy import update

from app import db
from app.features.asignatura.models import (
    Asignatura,
    AsignaturaDataset,
    AsignaturaFile,
)
from app.features.auth.models import User
from app.features.dataset.models import Author, DataSet, DSMetaData, PublicationType
from app.features.dataset.repositories import DSMetaDataRepository
from app.features.dataset.storage import dataset_upload_dir
from app.features.explore import search_sync, services
from app.features.explore.models import DatasetSearchState
from app.features.explore.search_queries import FACETS
from app.features.featuremodel.models import FeatureModel, FMMetaData
from app.features.hubfile.models import Hubfile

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
    assert b"<title>Software Subjects | " in detail_response.data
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


def _search_client(test_app, monkeypatch):
    client = MagicMock()
    client.options.return_value = client
    client.indices.exists.return_value = False
    monkeypatch.setitem(test_app.config, "ELASTICSEARCH_URL", "http://search.test:9200")
    monkeypatch.setattr(search_sync, "create_search_client", lambda: client)
    monkeypatch.setattr(services, "create_search_client", lambda: client)
    return client


def _mock_bulk(monkeypatch, during_rebuild=None):
    def index_documents(client, actions, **kwargs):
        documents = [action["_source"] for action in actions]
        if during_rebuild is not None:
            during_rebuild(client)
        return len(documents), []

    monkeypatch.setattr(search_sync, "bulk", index_documents)


def test_commit_sync_and_failed_update_require_rebuild(test_app, test_client, monkeypatch):
    client = _search_client(test_app, monkeypatch)
    _mock_bulk(monkeypatch)

    with test_app.app_context():
        dataset = _make_dataset("Original", "", "Ada", "", datetime(2026, 1, 1), PublicationType.BOOK)
        dataset_id = dataset.id
        metadata_id = dataset.ds_meta_data_id
        dataset.ds_meta_data.dataset_doi = None
        db.session.commit()

        assert search_sync.rebuild_dataset_index() == 0
        assert search_sync.current_index_generation() == 0
        repository = DSMetaDataRepository()

        repository.update(metadata_id, dataset_doi="10.1234/published")
        assert client.index.call_args.kwargs["id"] == str(dataset_id)
        assert search_sync.current_index_generation() == 1

        with monkeypatch.context() as failed_commit:

            def reject_commit():
                raise RuntimeError("rolled back")

            failed_commit.setattr(db.session, "commit", reject_commit)
            with pytest.raises(RuntimeError, match="rolled back"):
                repository.update(metadata_id, title="Rolled back")
            db.session.rollback()
        assert client.index.call_count == 1
        assert search_sync.current_index_generation() == 1

        client.index.side_effect = RuntimeError("engine unavailable")
        repository.update(metadata_id, title="Still committed")
        assert db.session.get(DSMetaData, metadata_id).title == "Still committed"
        assert search_sync.current_index_generation() is None

    client.index.side_effect = None
    response = test_client.post("/explore", json={"query": "committed", "include_facets": True})
    assert [row["title"] for row in response.json["datasets"]] == ["Still committed"]
    assert response.json["facets"] is None
    client.search.assert_not_called()

    with test_app.app_context():
        assert search_sync.rebuild_dataset_index() == 1
        assert search_sync.rebuild_dataset_index() == 1
        assert search_sync.current_index_generation() == 2

        DSMetaDataRepository().update(metadata_id, dataset_doi=None)
        client.delete.assert_called_once_with(index=search_sync.DATASET_INDEX, id=str(dataset_id), refresh=True)
        assert search_sync.current_index_generation() == 3


def test_late_update_reads_latest_committed_dataset(test_app, test_client, monkeypatch):
    client = _search_client(test_app, monkeypatch)
    _mock_bulk(monkeypatch)
    committed = []
    sync = search_sync._sync_committed_dataset
    monkeypatch.setattr(search_sync, "_sync_committed_dataset", lambda *change: committed.append(change))

    with test_app.app_context():
        dataset = _make_dataset("Original", "", "Ada", "", datetime(2026, 1, 1), PublicationType.BOOK)
        metadata_id = dataset.ds_meta_data_id
        db.session.rollback()
        assert search_sync.rebuild_dataset_index() == 1

        repository = DSMetaDataRepository()
        repository.update(metadata_id, title="First update")
        repository.update(metadata_id, title="Latest update")
        assert search_sync.current_index_generation() is None

        for change in reversed(committed):
            sync(*change)
        assert [call.kwargs["document"]["title"] for call in client.index.call_args_list] == [
            "Latest update",
            "Latest update",
        ]
        assert search_sync.current_index_generation() == 2


def test_rebuild_stays_on_sql_if_datasets_change_midway(test_app, test_client, monkeypatch):
    client = _search_client(test_app, monkeypatch)

    def commit_another_change(_client):
        with db.engine.begin() as connection:
            connection.execute(update(DatasetSearchState).values(generation=DatasetSearchState.generation + 1))

    _mock_bulk(monkeypatch, during_rebuild=commit_another_change)
    with test_app.app_context():
        with pytest.raises(RuntimeError, match="Datasets changed"):
            search_sync.rebuild_dataset_index()
        assert search_sync.current_index_generation() is None

    response = test_client.post("/explore", json={"include_facets": True})
    assert response.json == {"datasets": [], "facets": None}
    client.search.assert_not_called()


def test_ranked_search_keeps_only_current_results_and_falls_back_on_timeout(test_app, test_client, monkeypatch):
    client = _search_client(test_app, monkeypatch)
    _mock_bulk(monkeypatch)
    _seed_corpus(test_app)
    with test_app.app_context():
        assert search_sync.rebuild_dataset_index() == 3
        first = DSMetaData.query.filter_by(title="Smart Home").one().data_set.id
        second = DSMetaData.query.filter_by(title="Home Banking").one().data_set.id

    hit = {"_id": str(first), "highlight": {"files.text": ["&lt;b&gt; <mark>local</mark> file"]}}
    buckets = {name: {"buckets": []} for name in FACETS}
    buckets["tags"] = {"buckets": [{"key": "iot", "doc_count": 1}]}
    client.search.return_value = {"aggregations": buckets, "hits": {"hits": [hit, {"_id": str(second)}]}}
    response = test_client.post("/explore", json={"query": "local", "include_facets": True})
    assert [row["id"] for row in response.json["datasets"]] == [first, second]
    assert response.json["datasets"][0]["highlight"] == [
        {"text": "<b> ", "match": False},
        {"text": "local", "match": True},
        {"text": " file", "match": False},
    ]
    assert response.json["facets"]["tags"] == [{"value": "iot", "count": 1}]

    client.search.return_value = {"aggregations": buckets, "hits": {"hits": []}}
    response = test_client.post("/explore", json={"query": "home", "include_facets": True})
    assert response.json["datasets"] == []
    assert response.json["facets"] is not None

    client.search.return_value = {"aggregations": buckets, "hits": {"hits": [{"_id": "999999"}]}}
    response = test_client.post("/explore", json={"query": "home", "include_facets": True})
    assert response.json["facets"] is None
    assert len(response.json["datasets"]) == 2

    client.search.side_effect = TimeoutError("engine timeout")
    response = test_client.post(
        "/explore",
        json={
            "query": "home",
            "include_facets": True,
            "tags": ["home"],
            "authors": ["Alice Doe"],
            "publication_type": "article",
            "date_from": "2024-01-01",
            "date_to": "2024-01-01",
        },
    )
    assert response.json["facets"] is None
    assert [row["id"] for row in response.json["datasets"]] == [first]
    response = test_client.post("/explore", json={"tags": ["hom"], "include_facets": True})
    assert response.json["datasets"] == []


@pytest.mark.skipif(not os.getenv("ELASTICSEARCH_TEST_URL"), reason="requires an isolated Elasticsearch node")
def test_real_index_rebuild_find_file_text_facets_and_remove_stale_entries(
    test_app, test_client, monkeypatch, tmp_path
):
    monkeypatch.setitem(test_app.config, "ELASTICSEARCH_URL", os.environ["ELASTICSEARCH_TEST_URL"])
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        dataset = _make_dataset("Smart Home", "", "Ada", "iot, home", datetime(2024, 1, 1), PublicationType.BOOK)
        dataset_id = dataset.id
        upload = dataset_upload_dir(dataset.user_id, dataset.id)
        upload.mkdir(parents=True)
        (upload / "model.uvl").write_text("onlyuvlmarker", encoding="utf-8")
        dataset.feature_models[0].files.append(Hubfile(name="model.uvl", checksum="a", size=13))

        metadata = DSMetaData(
            title="Course catalog",
            description="",
            dataset_doi="10.1234/catalog",
            publication_type=PublicationType.JOURNAL_ARTICLE,
            tags="education",
        )
        course = AsignaturaDataset(user_id=_owner().id, ds_meta_data=metadata, created_at=datetime(2024, 3, 1))
        course_file = AsignaturaFile(name="1234567.json", checksum="a", size=25)
        course.asignatura_files.append(course_file)
        course.asignaturas.append(
            Asignatura(
                archivo=course_file,
                codigo="1234567",
                nombre="Systems",
                curso=4,
                duracion="C1",
                creditos=6,
                tipo_formacion="OB",
                departamento="Computing",
                profesores=[],
                url_ficha="https://example.com/1234567",
            )
        )
        db.session.add(course)
        db.session.flush()
        course_id = course.id
        upload = dataset_upload_dir(course.user_id, course.id)
        upload.mkdir(parents=True)
        (upload / "1234567.json").write_text('{"value":"onlyjsonmarker"}', encoding="utf-8")
        db.session.commit()

        assert search_sync.rebuild_dataset_index() == 2

    for marker, expected_id in [("onlyuvlmarker", dataset_id), ("onlyjsonmarker", course_id)]:
        response = test_client.post("/explore", json={"query": marker, "include_facets": True})
        assert response.status_code == 200
        assert [row["id"] for row in response.json["datasets"]] == [expected_id]
        assert any(part == {"text": marker, "match": True} for part in response.json["datasets"][0]["highlight"])
        assert response.json["facets"]["date"][0]["count"] == 1

    response = test_client.post(
        "/explore",
        json={
            "include_facets": True,
            "tags": ["home"],
            "authors": ["Ada"],
            "publication_type": "book",
            "date_from": "2024-01-01",
            "date_to": "2024-01-01",
        },
    )
    assert [row["id"] for row in response.json["datasets"]] == [dataset_id]
    assert response.json["facets"]["date"] == [{"value": "2024-01-01", "count": 1}]

    with test_app.app_context():
        course = db.session.get(AsignaturaDataset, course_id)
        course.ds_meta_data.dataset_doi = None
        db.session.commit()
        assert search_sync.rebuild_dataset_index() == 1
        assert search_sync.rebuild_dataset_index() == 1

    response = test_client.post("/explore", json={"query": "onlyjsonmarker", "include_facets": True})
    assert response.json["datasets"] == []
    assert response.json["facets"] is not None
