from html import unescape
from re import split

from app.features.dataset.models import PublicationType
from app.features.explore.search_sync import DATASET_INDEX

SEARCH_FIELDS = [
    "title^4",
    "description^2",
    "authors.name^2",
    "authors.affiliation",
    "authors.orcid",
    "tags^2",
    "feature_models.filename",
    "feature_models.title",
    "feature_models.description",
    "feature_models.publication_doi",
    "feature_models.tags",
    "subjects.code^2",
    "subjects.name^2",
    "subjects.department",
    "files.name",
    "files.text",
]
FACET_FIELDS = {"tags": "tags.keyword", "authors": "authors.name.keyword", "publication_type": "publication_type"}
FACETS = {name: {"terms": {"field": field, "size": 100}} for name, field in FACET_FIELDS.items()}
FACETS["date"] = {
    "date_histogram": {
        "field": "created_at",
        "calendar_interval": "day",
        "format": "yyyy-MM-dd",
        "min_doc_count": 1,
    }
}
PAGE_SIZE = 200


def _search_parameters(query, sorting, publication_type, tags, authors, start, end):
    filters = []
    if tags:
        filters.append({"terms": {FACET_FIELDS["tags"]: tags}})
    if authors:
        filters.append({"terms": {FACET_FIELDS["authors"]: authors}})
    if publication_type in {member.value for member in PublicationType}:
        filters.append({"term": {"publication_type": publication_type}})

    date_range = {}
    if start is not None:
        date_range["gte"] = start.isoformat()
    if end is not None:
        date_range["lt"] = end.isoformat()
    if date_range:
        filters.append({"range": {"created_at": date_range}})

    match = {"multi_match": {"query": query, "fields": SEARCH_FIELDS}} if query else {"match_all": {}}
    order = (
        {"_score": "desc"}
        if sorting == "relevance" and query
        else {"created_at": "asc" if sorting == "oldest" else "desc"}
    )
    parameters = {
        "_source": False,
        "size": PAGE_SIZE,
        "query": {"bool": {"must": [match], "filter": filters}},
        "sort": [order, {"dataset_id": "asc"}],
        "aggs": FACETS,
    }
    if query:
        parameters["highlight"] = {
            "encoder": "html",
            "pre_tags": ["<mark>"],
            "post_tags": ["</mark>"],
            "fragment_size": 150,
            "number_of_fragments": 1,
            "fields": {field.split("^")[0]: {} for field in SEARCH_FIELDS},
        }
    return parameters


def search_index(client, *, query, sorting, publication_type, tags, authors, start, end):
    parameters = _search_parameters(query, sorting, publication_type, tags, authors, start, end)
    with client:
        bounded_client = client.options(request_timeout=2, max_retries=0)
        response = _search_page(bounded_client, parameters)
        facets = {
            name: [
                {"value": bucket.get("key_as_string", bucket["key"]), "count": bucket["doc_count"]}
                for bucket in response["aggregations"][name]["buckets"]
            ]
            for name in FACETS
        }

        hits = response["hits"]["hits"]
        all_hits = list(hits)
        while len(hits) == PAGE_SIZE:
            parameters.pop("aggs", None)
            parameters["search_after"] = hits[-1]["sort"]
            response = _search_page(bounded_client, parameters)
            hits = response["hits"]["hits"]
            all_hits.extend(hits)

    return all_hits, facets


def _search_page(client, parameters):
    response = client.search(index=DATASET_INDEX, body=parameters, allow_partial_search_results=False)
    if response.get("timed_out"):
        raise TimeoutError("Elasticsearch returned a partial search.")
    return response


def highlight_parts(hit):
    fields = hit.get("highlight", {})
    for field in SEARCH_FIELDS:
        fragments = fields.get(field.split("^")[0])
        if fragments:
            return [
                {"text": unescape(part), "match": index % 4 == 2}
                for index, part in enumerate(split("(<mark>|</mark>)", fragments[0]))
                if part and index % 2 == 0
            ]
    return []
