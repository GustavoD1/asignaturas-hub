"""Service tests for published dataset access."""

import pytest

from app import db
from app.features.asignatura.models import AsignaturaDataset
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import DSMetaData, PublicationType, UVLDataset
from app.features.dataset.services import PublishedDatasetService

pytestmark = pytest.mark.service


def test_service_exposes_only_published_datasets(test_app, clean_database):
    with test_app.app_context():
        owner = UserRepository().create(
            email="owner@example.com",
            password="secret",
        )

        published = AsignaturaDataset(
            user_id=owner.id,
            ds_meta_data=DSMetaData(
                title="Published subjects",
                description="Published dataset",
                publication_type=PublicationType.NONE,
                dataset_doi="10.1234/subjects",
            ),
        )

        draft = UVLDataset(
            user_id=owner.id,
            ds_meta_data=DSMetaData(
                title="Draft",
                description="Unpublished dataset",
                publication_type=PublicationType.NONE,
            ),
        )

        db.session.add_all([published, draft])
        db.session.commit()

        service = PublishedDatasetService()

        assert [dataset.id for dataset in service.get_published_datasets()] == [published.id]

        assert service.get_published_dataset(published.id).id == published.id
        assert service.get_published_dataset(draft.id) is None
        assert service.get_published_dataset(999999) is None


def test_service_returns_empty_list_without_datasets(
    test_app,
    clean_database,
):
    with test_app.app_context():
        service = PublishedDatasetService()

        assert service.get_published_datasets() == []
