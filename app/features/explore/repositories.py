import re

import unidecode
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import and_, func, or_

from app.features.asignatura.models import Asignatura
from app.features.dataset.models import (
    Author,
    BaseDataset,
    DSMetaData,
    PublicationType,
)
from app.features.featuremodel.models import FeatureModel, FMMetaData


class ExploreRepository(BaseRepository):
    def __init__(self):
        super().__init__(BaseDataset)

    def filter(
        self,
        query="",
        sorting="newest",
        publication_type="any",
        tags=None,
        authors=None,
        start=None,
        end=None,
        **kwargs,
    ):
        normalized_query = unidecode.unidecode(query).lower()
        cleaned_query = re.sub(r'[,.":\'()\[\]^;!¡¿?]', "", normalized_query)

        filters = []

        for word in cleaned_query.split():
            pattern = f"%{word}%"

            # Search in metadata shared by all dataset types.
            filters.extend(
                [
                    DSMetaData.title.ilike(pattern),
                    DSMetaData.description.ilike(pattern),
                    DSMetaData.tags.ilike(pattern),
                    DSMetaData.authors.any(
                        or_(
                            Author.name.ilike(pattern),
                            Author.affiliation.ilike(pattern),
                            Author.orcid.ilike(pattern),
                        )
                    ),
                ]
            )

            # Search in UVL-specific metadata.
            uvl_match = (
                FeatureModel.query.join(FeatureModel.fm_meta_data)
                .filter(FeatureModel.data_set_id == BaseDataset.id)
                .filter(
                    or_(
                        FMMetaData.uvl_filename.ilike(pattern),
                        FMMetaData.title.ilike(pattern),
                        FMMetaData.description.ilike(pattern),
                        FMMetaData.publication_doi.ilike(pattern),
                        FMMetaData.tags.ilike(pattern),
                    )
                )
                .exists()
            )

            # Search in Asignatura-specific fields.
            asignatura_match = (
                Asignatura.query.filter(Asignatura.dataset_id == BaseDataset.id)
                .filter(
                    or_(
                        Asignatura.codigo.ilike(pattern),
                        Asignatura.nombre.ilike(pattern),
                        Asignatura.departamento.ilike(pattern),
                    )
                )
                .exists()
            )

            filters.extend([uvl_match, asignatura_match])

        datasets = self.public_datasets()

        if filters:
            datasets = datasets.filter(or_(*filters))

        if publication_type != "any":
            matching_type = next(
                (member for member in PublicationType if member.value.lower() == publication_type),
                None,
            )

            if matching_type is not None:
                datasets = datasets.filter(DSMetaData.publication_type == matching_type)

        if tags:
            trimmed_tags = func.regexp_replace(
                func.regexp_replace(DSMetaData.tags, "^[[:space:]]+|[[:space:]]+$", ""),
                "[[:space:]]*,[[:space:]]*",
                ",",
            )
            datasets = datasets.filter(or_(*(func.find_in_set(tag, trimmed_tags) > 0 for tag in tags)))
        if authors:
            datasets = datasets.filter(DSMetaData.authors.any(Author.name.in_(authors)))
        if start is not None:
            datasets = datasets.filter(self.model.created_at >= start)
        if end is not None:
            datasets = datasets.filter(self.model.created_at < end)

        if sorting == "oldest":
            datasets = datasets.order_by(self.model.created_at.asc())
        else:
            datasets = datasets.order_by(self.model.created_at.desc())

        return datasets.all()

    def public_datasets(self):
        """Return the dataset query shared by public Explore and its search index."""
        uvl_has_models = (
            FeatureModel.query.join(FeatureModel.fm_meta_data)
            .filter(FeatureModel.data_set_id == BaseDataset.id)
            .exists()
        )
        asignatura_has_subjects = Asignatura.query.filter(Asignatura.dataset_id == BaseDataset.id).exists()

        return self.model.query.join(BaseDataset.ds_meta_data).filter(
            func.trim(DSMetaData.dataset_doi) != "",
            or_(
                and_(BaseDataset.dataset_type == "uvl", uvl_has_models),
                and_(BaseDataset.dataset_type == "asignatura", asignatura_has_subjects),
            ),
        )
