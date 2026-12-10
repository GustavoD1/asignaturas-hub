"""Repository tests for public dataset visibility."""

import pytest

from app import db
from app.features.asignatura.models import AsignaturaDataset
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import DSMetaData, PublicationType, UVLDataset
from app.features.dataset.repositories import PublishedDatasetRepository

pytestmark = pytest.mark.repository


def _make_dataset(user, model, title, doi=None):
    metadata = DSMetaData(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.NONE,
        dataset_doi=doi,
    )

    dataset = model(
        user_id=user.id,
        ds_meta_data=metadata,
    )

    db.session.add(dataset)
    db.session.commit()

    return dataset


def test_lists_published_datasets_of_all_types(test_app, clean_database):
    with test_app.app_context():
        owner = UserRepository().create(
            email="owner@example.com",
            password="secret",
        )

        other = UserRepository().create(
            email="other@example.com",
            password="secret",
        )

        uvl = _make_dataset(
            owner,
            UVLDataset,
            "Published UVL",
            "10.1234/uvl",
        )

        asignatura = _make_dataset(
            other,
            AsignaturaDataset,
            "Published subjects",
            "10.1234/subjects",
        )

        datasets = PublishedDatasetRepository().get_published_datasets()

        assert {dataset.id for dataset in datasets} == {
            uvl.id,
            asignatura.id,
        }

        assert {dataset.dataset_type for dataset in datasets} == {
            "uvl",
            "asignatura",
        }


@pytest.mark.parametrize("doi", [None, ""])
def test_excludes_unpublished_datasets(test_app, clean_database, doi):
    with test_app.app_context():
        owner = UserRepository().create(
            email="owner@example.com",
            password="secret",
        )

        draft = _make_dataset(
            owner,
            UVLDataset,
            "Unpublished dataset",
            doi,
        )

        repository = PublishedDatasetRepository()

        assert repository.get_published_datasets() == []
        assert repository.get_published_dataset(draft.id) is None


@pytest.mark.parametrize("model", [UVLDataset, AsignaturaDataset])
def test_retrieves_published_dataset_by_id(
    test_app,
    clean_database,
    model,
):
    with test_app.app_context():
        owner = UserRepository().create(
            email="owner@example.com",
            password="secret",
        )

        dataset = _make_dataset(
            owner,
            model,
            "Published dataset",
            "10.1234/published",
        )

        found = PublishedDatasetRepository().get_published_dataset(dataset.id)

        assert found is not None
        assert found.id == dataset.id
        assert isinstance(found, model)


def test_returns_none_for_unknown_dataset(test_app, clean_database):
    with test_app.app_context():
        repository = PublishedDatasetRepository()

        assert repository.get_published_dataset(999999) is None


def test_returns_empty_list_without_datasets(test_app, clean_database):
    with test_app.app_context():
        assert PublishedDatasetRepository().get_published_datasets() == []
