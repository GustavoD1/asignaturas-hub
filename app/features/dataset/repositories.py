import logging
from datetime import datetime, timezone
from typing import Optional

from flask_login import current_user
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import desc

from app.features.dataset.models import (
    Author,
    BaseDataset,
    DataSet,
    DOIMapping,
    DSDownloadRecord,
    DSMetaData,
    DSViewRecord,
)

logger = logging.getLogger(__name__)


class AuthorRepository(BaseRepository):
    def __init__(self):
        super().__init__(Author)


class DSDownloadRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSDownloadRecord)

    def total_dataset_downloads(self) -> int:
        return self.model.query.count()

    def find_by_user_dataset_cookie(self, user_id, dataset_id: int, cookie: str):
        return self.model.query.filter_by(user_id=user_id, dataset_id=dataset_id, download_cookie=cookie).first()


class DSMetaDataRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSMetaData)

    def update(self, id, **kwargs):
        indexed_fields = {"title", "description", "authors", "tags", "publication_type", "dataset_doi"}
        if not indexed_fields.intersection(kwargs):
            return super().update(id, **kwargs)

        metadata = self.get_by_id(id)
        if metadata is None:
            return None

        dataset = metadata.data_set
        should_sync = dataset is not None and (metadata.dataset_doi or kwargs.get("dataset_doi"))
        for key, value in kwargs.items():
            setattr(metadata, key, value)
        if should_sync:
            from app.features.explore.search_sync import commit_dataset_change

            commit_dataset_change(dataset.id)
        else:
            self.session.commit()
        return metadata

    def filter_by_doi(self, doi: str) -> Optional[DSMetaData]:
        return self.model.query.filter_by(dataset_doi=doi).first()


class DSViewRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSViewRecord)

    def total_dataset_views(self) -> int:
        return self.model.query.count()

    def the_record_exists(self, dataset: DataSet, user_cookie: str):
        return self.model.query.filter_by(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_cookie=user_cookie,
        ).first()

    def create_new_record(self, dataset: DataSet, user_cookie: str) -> DSViewRecord:
        return self.create(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_date=datetime.now(timezone.utc),
            view_cookie=user_cookie,
        )


class DataSetRepository(BaseRepository):
    def __init__(self):
        super().__init__(DataSet)

    def get_synchronized(self, current_user_id: int) -> BaseDataset:
        return (
            BaseDataset.query.join(DSMetaData)
            .filter(BaseDataset.user_id == current_user_id, DSMetaData.dataset_doi.isnot(None))
            .order_by(BaseDataset.created_at.desc())
            .all()
        )

    def get_unsynchronized(self, current_user_id: int) -> BaseDataset:
        return (
            BaseDataset.query.join(DSMetaData)
            .filter(BaseDataset.user_id == current_user_id, DSMetaData.dataset_doi.is_(None))
            .order_by(BaseDataset.created_at.desc())
            .all()
        )

    def get_unsynchronized_dataset(self, current_user_id: int, dataset_id: int) -> BaseDataset:
        return (
            BaseDataset.query.join(DSMetaData)
            .filter(
                BaseDataset.user_id == current_user_id, BaseDataset.id == dataset_id, DSMetaData.dataset_doi.is_(None)
            )
            .first()
        )

    def count_synchronized_datasets(self):
        return BaseDataset.query.join(DSMetaData).filter(DSMetaData.dataset_doi.isnot(None)).count()

    def count_unsynchronized_datasets(self):
        return BaseDataset.query.join(DSMetaData).filter(DSMetaData.dataset_doi.is_(None)).count()

    def paginate_for_user(self, user_id: int, page: int, per_page: int):
        return (
            self.model.query.filter(DataSet.user_id == user_id)
            .order_by(DataSet.created_at.desc())
            .paginate(page=page, per_page=per_page, error_out=False)
        )

    def count_for_user(self, user_id: int) -> int:
        return self.model.query.filter(DataSet.user_id == user_id).count()

    def latest_synchronized(self):
        return (
            BaseDataset.query.join(DSMetaData)
            .filter(DSMetaData.dataset_doi.isnot(None))
            .order_by(desc(BaseDataset.id))
            .limit(5)
            .all()
        )


class DOIMappingRepository(BaseRepository):
    def __init__(self):
        super().__init__(DOIMapping)

    def get_new_doi(self, old_doi: str) -> str:
        return self.model.query.filter_by(dataset_doi_old=old_doi).first()


class PublishedDatasetRepository(BaseRepository):
    """Provide read access to published datasets of any supported type."""

    def __init__(self):
        super().__init__(BaseDataset)

    def _published_query(self):
        return self.model.query.join(self.model.ds_meta_data).filter(
            DSMetaData.dataset_doi.isnot(None),
            DSMetaData.dataset_doi != "",
        )

    def get_published_datasets(self):
        return (
            self._published_query()
            .order_by(
                self.model.created_at.desc(),
                self.model.id.desc(),
            )
            .all()
        )

    def get_published_dataset(self, dataset_id: int):
        return self._published_query().filter(self.model.id == dataset_id).first()
