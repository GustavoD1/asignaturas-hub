from flask import jsonify, render_template, request

from app.features.explore import explore_bp
from app.features.explore.forms import ExploreForm
from app.features.explore.serializers import serialize_explore_dataset
from app.features.explore.services import ExploreService

explore_service = ExploreService()


@explore_bp.route("/explore", methods=["GET"])
def index():
    return render_template(
        "explore/index.html",
        form=ExploreForm(),
        query=request.args.get("query", ""),
    )


@explore_bp.route("/explore", methods=["POST"])
def search():
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify(error="Search criteria must be an object."), 400

    include_facets = payload.pop("include_facets", False) is True
    try:
        result = explore_service.search(**payload)
    except ValueError as error:
        return jsonify(error=str(error)), 400

    if not include_facets:
        return jsonify([serialize_explore_dataset(dataset) for dataset in result.datasets])

    return jsonify(
        datasets=[
            {**serialize_explore_dataset(dataset), "highlight": result.highlights.get(dataset.id, [])}
            for dataset in result.datasets
        ],
        facets=result.facets,
    )
