from flask import url_for

from app.features.asignatura.models import AsignaturaDataset
from app.features.dataset.models import UVLDataset


def serialize_explore_dataset(dataset):
    """Serialize a dataset for the Explore search results."""

    # Preserve the existing UVL serialization.
    if isinstance(dataset, UVLDataset):
        return dataset.to_dict()

    # Serialize academic datasets using their shared metadata.
    if isinstance(dataset, AsignaturaDataset):
        metadata = dataset.ds_meta_data

        return {
            "id": dataset.id,
            "dataset_type": "asignatura",
            "title": metadata.title,
            "created_at": dataset.created_at,
            "description": metadata.description,
            "authors": [author.to_dict() for author in metadata.authors],
            "publication_type": dataset.get_cleaned_publication_type(),
            "publication_doi": metadata.publication_doi,
            "dataset_doi": metadata.dataset_doi,
            "tags": metadata.tags.split(",") if metadata.tags else [],
            "url": (
                url_for(
                    "dataset.subdomain_index",
                    doi=metadata.dataset_doi,
                    _external=True,
                )
                if metadata.dataset_doi
                else None
            ),
            "download": (
                url_for("asignatura.download_dataset", dataset_id=dataset.id) if metadata.dataset_doi else None
            ),
            "zenodo": dataset.get_zenodo_url(),
            "files_count": dataset.get_files_count(),
            "total_size_in_bytes": dataset.get_file_total_size(),
            "total_size_in_human_format": (dataset.get_file_total_size_for_human()),
        }

    raise TypeError(f"Unsupported dataset type: {type(dataset).__name__}")
