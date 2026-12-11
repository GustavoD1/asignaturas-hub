"""Repository-level tests for explore — the dataset search query against the DB."""

from datetime import datetime

import pytest

from app import db
from app.features.asignatura.models import (
    Asignatura,
    AsignaturaDataset,
    AsignaturaFile,
)
from app.features.auth.models import User
from app.features.dataset.models import Author, DataSet, DSMetaData, PublicationType
from app.features.dataset.storage import dataset_upload_dir
from app.features.explore import search_documents
from app.features.explore.repositories import ExploreRepository
from app.features.explore.search_documents import build_dataset_document
from app.features.featuremodel.models import FeatureModel, FMMetaData
from app.features.hubfile.models import Hubfile

pytestmark = pytest.mark.repository


def _owner():
    user = User.query.filter_by(email="owner@example.com").first()
    if user is None:
        user = User(email="owner@example.com")
        user.set_password("ownerpass")
        db.session.add(user)
        db.session.flush()
    return user


def _make_dataset(
    title,
    description="a description",
    author_name="Anonymous Author",
    tags="",
    created_at=None,
    publication_type=PublicationType.JOURNAL_ARTICLE,
    dataset_doi="10.1234/default",
    with_feature_model=True,
):
    ds_meta_data = DSMetaData(
        title=title,
        description=description,
        publication_type=publication_type,
        dataset_doi=dataset_doi,
        tags=tags,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(Author(name=author_name, affiliation="Some University", ds_meta_data_id=ds_meta_data.id))
    dataset = DataSet(
        user_id=_owner().id,
        ds_meta_data_id=ds_meta_data.id,
        created_at=created_at or datetime(2024, 1, 1),
    )
    db.session.add(dataset)
    db.session.flush()
    if with_feature_model:
        fm_meta_data = FMMetaData(
            uvl_filename=f"{title.lower().replace(' ', '_')}.uvl",
            title=title,
            description=description,
            publication_type=publication_type,
            tags=tags,
        )
        db.session.add(fm_meta_data)
        db.session.flush()
        db.session.add(FeatureModel(data_set_id=dataset.id, fm_meta_data_id=fm_meta_data.id))
    db.session.commit()
    return dataset


def _make_asignatura_dataset(
    title,
    dataset_doi="10.1234/asignatura-test",
    with_subject=True,
):
    """Create an AsignaturaDataset for Explore repository tests."""

    metadata = DSMetaData(
        title=title,
        description="Academic subjects dataset",
        publication_type=PublicationType.JOURNAL_ARTICLE,
        dataset_doi=dataset_doi,
        tags="university,education",
    )

    dataset = AsignaturaDataset(
        user_id=_owner().id,
        ds_meta_data=metadata,
        created_at=datetime(2024, 6, 1),
    )

    if with_subject:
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

    return dataset


def _seed_corpus():
    """Three searchable datasets plus two the query is expected to drop."""
    _make_dataset(
        title="Smart Home",
        description="home automation product line",
        author_name="Alice Doe",
        tags="iot,home",
        created_at=datetime(2024, 1, 1),
        publication_type=PublicationType.JOURNAL_ARTICLE,
    )
    _make_dataset(
        title="Car Configurator",
        description="vehicle variability",
        author_name="Bob Roe",
        tags="automotive",
        created_at=datetime(2024, 2, 1),
        publication_type=PublicationType.BOOK,
    )
    _make_dataset(
        title="Home Banking",
        description="finance product line",
        author_name="Carol Poe",
        tags="finance",
        created_at=datetime(2024, 3, 1),
        publication_type=PublicationType.JOURNAL_ARTICLE,
    )
    # Never returned: the query requires a non-null dataset_doi.
    _make_dataset(title="Draft Home", dataset_doi=None, created_at=datetime(2024, 4, 1))
    # Never returned: the query inner-joins feature models.
    _make_dataset(title="Modelless Home", with_feature_model=False, created_at=datetime(2024, 5, 1))


def _titles(datasets):
    return [dataset.ds_meta_data.title for dataset in datasets]


def test_search_document_includes_uvl_metadata_and_stored_text(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset = _make_dataset("Configuración", author_name="Ana Gómez", tags="web, , móviles")
    feature = dataset.feature_models[0]
    feature.files.append(Hubfile(name="model.uvl", checksum="a" * 64, size=48))
    db.session.commit()
    directory = dataset_upload_dir(dataset.user_id, dataset.id)
    directory.mkdir(parents=True)
    (directory / "model.uvl").write_text("features\n    PaymentService", encoding="utf-8")

    document = build_dataset_document(dataset.id)

    assert document["dataset_id"] == dataset.id
    assert document["dataset_type"] == "uvl"
    assert document["title"] == "Configuración"
    assert document["description"] == "a description"
    assert document["authors"] == [{"name": "Ana Gómez", "affiliation": "Some University", "orcid": None}]
    assert document["tags"] == ["web", "móviles"]
    assert document["publication_type"] == "article"
    assert document["created_at"] == "2024-01-01T00:00:00"
    assert document["feature_models"][0]["title"] == "Configuración"
    assert document["files"] == [{"name": "model.uvl", "text": "features\n    PaymentService"}]


def test_search_document_includes_asignatura_subjects_and_json(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset = _make_asignatura_dataset("Academic catalog")
    directory = dataset_upload_dir(dataset.user_id, dataset.id)
    directory.mkdir(parents=True)
    (directory / "1234567.json").write_text('{"description": "Distributed systems lab"}', encoding="utf-8")

    document = build_dataset_document(dataset.id)

    assert document["dataset_type"] == "asignatura"
    assert document["subjects"] == [
        {"code": "1234567", "name": "Software Engineering", "department": "Computer Science"}
    ]
    assert document["files"] == [{"name": "1234567.json", "text": '{"description": "Distributed systems lab"}'}]


def test_search_documents_share_explore_visibility(test_app, clean_database):
    public = _make_dataset("Public")
    draft = _make_asignatura_dataset("Unpublished", dataset_doi=None)
    draft.ds_meta_data.deposition_id = 42
    db.session.commit()
    hidden = [
        draft,
        _make_dataset("Missing models", with_feature_model=False),
        _make_asignatura_dataset("Missing subjects", with_subject=False),
        _make_dataset("Blank DOI", dataset_doi="   "),
        _make_dataset("Missing DOI", dataset_doi=None),
    ]

    assert [dataset.id for dataset in ExploreRepository().filter()] == [public.id]
    assert build_dataset_document(public.id)["dataset_id"] == public.id
    assert all(build_dataset_document(dataset.id) is None for dataset in hidden)
    assert build_dataset_document(0) is None


def test_search_document_skips_files_it_cannot_read_safely(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    dataset = _make_dataset("File handling")
    model = dataset.feature_models[0]
    for name in ("missing.uvl", "broken.uvl", "outside.uvl", "image.png", "good.uvl"):
        model.files.append(Hubfile(name=name, checksum="a" * 64, size=16))
    db.session.commit()
    directory = dataset_upload_dir(dataset.user_id, dataset.id)
    directory.mkdir(parents=True)
    (tmp_path / "outside.uvl").write_text("outside source", encoding="utf-8")
    (directory / "outside.uvl").symlink_to(tmp_path / "outside.uvl")
    (directory / "broken.uvl").write_bytes(b"\xff")
    (directory / "image.png").write_text("unsupported file", encoding="utf-8")
    (directory / "good.uvl").write_text("features", encoding="utf-8")

    document = build_dataset_document(dataset.id)

    assert document["title"] == "File handling"
    assert document["files"] == [{"name": "good.uvl", "text": "features"}]


def test_search_document_bounds_each_file_and_the_total(test_app, clean_database, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setattr(search_documents, "MAX_FILE_BYTES", 4)
    monkeypatch.setattr(search_documents, "MAX_DATASET_FILE_BYTES", 7)
    dataset = _make_dataset("Bounded files")
    directory = dataset_upload_dir(dataset.user_id, dataset.id)
    directory.mkdir(parents=True)
    for name, content in [("first.uvl", "abcédef"), ("second.uvl", "12345678"), ("third.uvl", "extra")]:
        dataset.feature_models[0].files.append(Hubfile(name=name, checksum="a" * 64, size=len(content.encode())))
        (directory / name).write_text(content, encoding="utf-8")
    db.session.commit()

    assert build_dataset_document(dataset.id)["files"] == [
        {"name": "first.uvl", "text": "abc"},
        {"name": "second.uvl", "text": "123"},
    ]


def test_blank_query_returns_every_eligible_dataset_newest_first(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        results = ExploreRepository().filter("")
        assert _titles(results) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_whitespace_only_query_behaves_like_a_blank_query(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreRepository().filter("   ")) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_query_narrows_results_to_matching_datasets(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("banking")) == ["Home Banking"]
        assert _titles(repository.filter("home")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("nothingmatchesthis")) == []


def test_query_matches_author_name_case_insensitively(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("alice")) == ["Smart Home"]
        assert _titles(repository.filter("ALICE")) == ["Smart Home"]


def test_query_matches_tags(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreRepository().filter("automotive")) == ["Car Configurator"]


def test_query_is_normalized_for_accents_and_punctuation(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("hóme")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("¿home?!")) == ["Home Banking", "Smart Home"]


def test_multiple_words_are_combined_with_or(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        results = ExploreRepository().filter("banking automotive")
        assert _titles(results) == ["Home Banking", "Car Configurator"]


def test_oldest_sorting_reverses_the_result_order(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("home", sorting="oldest")) == ["Smart Home", "Home Banking"]
        assert _titles(repository.filter("home", sorting="newest")) == ["Home Banking", "Smart Home"]


def test_datasets_without_a_doi_or_a_feature_model_are_never_returned(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("draft")) == []
        assert _titles(repository.filter("modelless")) == []


def test_publication_type_narrows_the_results(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", publication_type="book")) == ["Car Configurator"]
        assert _titles(repository.filter("", publication_type="article")) == ["Home Banking", "Smart Home"]


def test_unknown_publication_type_is_ignored(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", publication_type="any")) == _titles(
            repository.filter("", publication_type="not-a-publication-type")
        )


def test_tags_narrow_the_results(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", tags=["iot"])) == ["Smart Home"]
        assert _titles(repository.filter("", tags=["automotive", "finance"])) == ["Home Banking", "Car Configurator"]
        assert _titles(repository.filter("", tags=["nonexistent"])) == []


def test_tags_combine_with_the_query(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        # "home" alone matches two datasets; the tag narrows them to one.
        assert _titles(repository.filter("home")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("home", tags=["iot"])) == ["Smart Home"]


def test_explore_returns_both_dataset_types(test_app, clean_database):
    with test_app.app_context():
        _make_dataset(
            title="UVL Search",
            created_at=datetime(2024, 1, 1),
        )

        _make_asignatura_dataset(
            title="University Subjects",
        )

        repository = ExploreRepository()

        results = repository.filter("")

        assert _titles(results) == [
            "University Subjects",
            "UVL Search",
        ]

        assert isinstance(results[0], AsignaturaDataset)


def test_explore_searches_asignatura_fields(test_app, clean_database):
    with test_app.app_context():
        _make_asignatura_dataset(
            title="University Subjects",
        )

        repository = ExploreRepository()

        # Search by subject code.
        assert _titles(repository.filter("1234567")) == ["University Subjects"]

        # Search by subject name.
        assert _titles(repository.filter("Engineering")) == ["University Subjects"]

        # Search by department.
        assert _titles(repository.filter("Computer Science")) == ["University Subjects"]


def test_explore_excludes_invalid_asignatura_datasets(
    test_app,
    clean_database,
):
    with test_app.app_context():
        _make_asignatura_dataset(
            title="Published Subjects",
        )

        _make_asignatura_dataset(
            title="Draft Subjects",
            dataset_doi=None,
        )

        _make_asignatura_dataset(
            title="Empty Subjects",
            with_subject=False,
        )

        repository = ExploreRepository()

        assert _titles(repository.filter("")) == ["Published Subjects"]
