from flask import current_app, jsonify, request
from flask_restful import Resource

from app.features.api_keys.decorators import require_api_key
from app.features.dataset.services import (
    DataSetService,
    PublishedDatasetService,
    SizeService,
)
from app.features.explore.services import ExploreService


def serialize_dataset(dataset):
    """Serialize a published dataset independently of its subtype."""
    return {
        "dataset_id": dataset.id,
        "created": dataset.created_at.isoformat(),
        "name": dataset.name(),
        "doi": DataSetService().get_uvlhub_doi(dataset),
        "files": [
            {
                "file_id": file.id,
                "file_name": file.name,
                "size": SizeService().get_human_readable_size(file.size),
            }
            for file in dataset.files()
        ],
    }


class DataSetResource(Resource):
    """Provide authenticated read access to published datasets."""

    def get(self, id=None):
        return current_app.make_response(self._get(id))

    @require_api_key("read:datasets")
    def _get(self, id=None):
        service = PublishedDatasetService()

        if id is None:
            datasets = service.get_published_datasets()

            return jsonify({"items": [serialize_dataset(dataset) for dataset in datasets]})

        dataset = service.get_published_dataset(id)

        if dataset is None:
            return jsonify({"message": "DataSet not found"}), 404

        return jsonify(serialize_dataset(dataset))


class DatasetSearchResource(Resource):
    """Provide authenticated access to the shared dataset search."""

    def get(self):
        return current_app.make_response(self._get())

    @require_api_key("read:search")
    def _get(self):
        query = request.args.get("q", "").strip()

        datasets = ExploreService().filter(query=query)

        published_datasets = [dataset for dataset in datasets if dataset.ds_meta_data.dataset_doi]

        return jsonify({"items": [serialize_dataset(dataset) for dataset in published_datasets]})


def init_blueprint_api(api):
    """Register the dataset REST resources."""
    api.add_resource(
        DataSetResource,
        "/api/v1/datasets/",
        endpoint="datasets",
    )
    api.add_resource(
        DataSetResource,
        "/api/v1/datasets/<int:id>",
        endpoint="dataset",
    )
    api.add_resource(
        DatasetSearchResource,
        "/api/v1/search",
        endpoint="dataset_search",
    )
