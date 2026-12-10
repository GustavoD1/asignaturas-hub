import re

import unidecode
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import and_, or_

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

    def filter(self, query="", sorting="newest", publication_type="any", tags=[], **kwargs):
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

        datasets = self.model.query.join(BaseDataset.ds_meta_data)

        # Preserve the existing UVL requirement:
        # a UVL dataset must contain at least one feature model.
        uvl_has_models = (
            FeatureModel.query.join(FeatureModel.fm_meta_data)
            .filter(FeatureModel.data_set_id == BaseDataset.id)
            .exists()
        )

        # An AsignaturaDataset must contain at least one subject.
        asignatura_has_subjects = Asignatura.query.filter(Asignatura.dataset_id == BaseDataset.id).exists()

        # Apply the appropriate requirement to each dataset type.
        datasets = datasets.filter(
            or_(
                and_(
                    BaseDataset.dataset_type == "uvl",
                    uvl_has_models,
                ),
                and_(
                    BaseDataset.dataset_type == "asignatura",
                    asignatura_has_subjects,
                ),
            )
        )

        # Only published datasets are publicly discoverable.
        datasets = datasets.filter(DSMetaData.dataset_doi.isnot(None))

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
            datasets = datasets.filter(or_(*(DSMetaData.tags.ilike(f"%{tag}%") for tag in tags)))

        if sorting == "oldest":
            datasets = datasets.order_by(self.model.created_at.asc())
        else:
            datasets = datasets.order_by(self.model.created_at.desc())

        return datasets.all()
