from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from elasticsearch import ApiError, TransportError
from flask import current_app
from splent_framework.services.BaseService import BaseService

from app.features.dataset.models import BaseDataset
from app.features.explore.repositories import ExploreRepository
from app.features.explore.search_index import create_search_client
from app.features.explore.search_queries import highlight_parts, search_index
from app.features.explore.search_sync import current_index_generation


@dataclass
class SearchResult:
    datasets: list[BaseDataset]
    facets: dict[str, list] | None = None
    highlights: dict[int, list] = field(default_factory=dict)


def _date_bound(value, *, end=False):
    if not value:
        return None
    try:
        day = date.fromisoformat(value)
        return datetime.combine(day + timedelta(days=end), time.min)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Use a valid YYYY-MM-DD date.") from error


def _selected_values(values):
    if values is None:
        return []
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise ValueError("Tags and authors must be lists of text values.")
    return [value.strip() for value in values if value.strip()]


class ExploreService(BaseService):
    def __init__(self):
        super().__init__(ExploreRepository())

    def filter(self, query="", sorting=None, publication_type="any", tags=None, **kwargs):
        return self.search(query, sorting, publication_type, tags, **kwargs).datasets

    def search(
        self,
        query="",
        sorting=None,
        publication_type="any",
        tags=None,
        authors=None,
        date_from=None,
        date_to=None,
        **kwargs,
    ):
        if not isinstance(query, str) or not isinstance(publication_type, str):
            raise ValueError("Query and publication type must be text values.")
        query = query.strip()
        sorting = sorting if sorting in ("oldest", "newest", "relevance") else ("relevance" if query else "newest")
        start, end = _date_bound(date_from), _date_bound(date_to, end=True)
        if start is not None and end is not None and start >= end:
            raise ValueError("Date added must start on or before its end date.")

        filters = {
            "query": query,
            "sorting": sorting,
            "publication_type": publication_type,
            "tags": _selected_values(tags),
            "authors": _selected_values(authors),
            "start": start,
            "end": end,
        }
        if current_app.config.get("ELASTICSEARCH_URL") and (generation := current_index_generation()) is not None:
            try:
                results = self._elasticsearch_search(generation, filters)
                if results is not None:
                    return results
            except (ApiError, TransportError, TimeoutError, ValueError) as error:
                current_app.logger.warning("Explore is using SQL after a search engine error: %s", error)
        return SearchResult(self.repository.filter(**filters))

    def _elasticsearch_search(self, generation, filters):
        hits, facets = search_index(create_search_client(), **filters)
        ids = [int(hit["_id"]) for hit in hits]
        datasets_by_id = (
            {dataset.id: dataset for dataset in self.repository.public_datasets().filter(BaseDataset.id.in_(ids)).all()}
            if ids
            else {}
        )

        # Do not expose snippets or counts if any contributing record is stale or a write raced the query.
        if len(datasets_by_id) != len(ids) or generation != current_index_generation():
            return None

        return SearchResult(
            datasets=[datasets_by_id[dataset_id] for dataset_id in ids],
            facets=facets,
            highlights={int(hit["_id"]): highlight_parts(hit) for hit in hits},
        )
