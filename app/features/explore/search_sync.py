from elasticsearch import NotFoundError
from elasticsearch.helpers import bulk
from flask import current_app
from sqlalchemy import select, text

from app import db
from app.features.dataset.models import BaseDataset
from app.features.explore.models import DatasetSearchState
from app.features.explore.repositories import ExploreRepository
from app.features.explore.search_documents import build_dataset_document
from app.features.explore.search_index import create_dataset_index, create_search_client, write_dataset_document

DATASET_INDEX = "explore-datasets"
STATE_ID = 1
BATCH_SIZE = 100


def _locked_state():
    return db.session.execute(
        select(DatasetSearchState)
        .where(DatasetSearchState.id == STATE_ID)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()


def current_index_generation():
    statement = select(DatasetSearchState.generation).where(
        DatasetSearchState.id == STATE_ID,
        DatasetSearchState.rebuilt_through.is_not(None),
        DatasetSearchState.pending == 0,
    )
    # A request's MariaDB transaction can retain an earlier read snapshot.
    with db.engine.connect() as connection:
        return connection.scalar(statement)


def commit_dataset_change(dataset_id):
    """Make index staleness visible in the same commit as the dataset change."""
    state = _locked_state()
    generation = None
    if state is not None:
        state.generation += 1
        state.pending += 1
        generation = state.generation
    db.session.commit()

    if generation is not None:
        _sync_committed_dataset(dataset_id, generation)


def _sync_committed_dataset(dataset_id, generation):
    try:
        client = create_search_client()
        if client is None:
            return

        with client, db.session.begin():
            # Serialize index writes while reading the latest committed version of the row.
            state = _locked_state()
            if state.rebuilt_through is None or generation <= state.rebuilt_through:
                return

            index_client = client.options(request_timeout=2, max_retries=0)
            document = build_dataset_document(dataset_id)
            if document is None:
                try:
                    index_client.delete(index=DATASET_INDEX, id=str(dataset_id), refresh=True)
                except NotFoundError as error:
                    if error.body.get("result") != "not_found":
                        raise
            else:
                write_dataset_document(index_client, DATASET_INDEX, document, refresh=True)
            state.pending -= 1
    except Exception:
        current_app.logger.exception(
            "Dataset %s was committed but search indexing failed. Run rosemary search:reindex.", dataset_id
        )


def _public_documents():
    last_id = 0
    while True:
        batch = (
            ExploreRepository()
            .public_datasets()
            .with_entities(BaseDataset.id)
            .filter(BaseDataset.id > last_id)
            .order_by(BaseDataset.id)
            .limit(BATCH_SIZE)
            .all()
        )
        if not batch:
            break

        for (dataset_id,) in batch:
            document = build_dataset_document(dataset_id)
            if document is not None:
                yield {"_id": str(dataset_id), "_source": document}
        last_id = batch[-1][0]
        db.session.rollback()


def rebuild_dataset_index():
    client = create_search_client()
    if client is None:
        raise RuntimeError("Set ELASTICSEARCH_URL for the environment to rebuild.")

    # Use a session-scoped MariaDB lock so rebuilds cannot overlap, without blocking dataset commits.
    lock = f"{db.engine.url.database}:explore-reindex"
    with client, db.engine.connect() as connection:
        if connection.scalar(text("SELECT GET_LOCK(:name, 0)"), {"name": lock}) != 1:
            raise RuntimeError("A search rebuild is already running.")

        try:
            return _rebuild(client)
        finally:
            db.session.rollback()
            connection.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": lock})


def _rebuild(client):
    with db.session.begin():
        state = _locked_state()
        if state is None:
            state = DatasetSearchState(id=STATE_ID, generation=0, pending=0)
            db.session.add(state)
        generation = state.generation
        state.rebuilt_through = None

    if client.indices.exists(index=DATASET_INDEX):
        cleared = client.delete_by_query(index=DATASET_INDEX, query={"match_all": {}}, refresh=True)
        if cleared.get("timed_out") or cleared.get("failures") or cleared.get("version_conflicts"):
            raise RuntimeError("Could not clear the dataset index.")
    else:
        create_dataset_index(client, DATASET_INDEX)

    count, _ = bulk(client, _public_documents(), index=DATASET_INDEX, chunk_size=BATCH_SIZE)
    client.indices.refresh(index=DATASET_INDEX)
    db.session.rollback()

    with db.session.begin():
        state = _locked_state()
        if state.generation != generation:
            raise RuntimeError("Datasets changed during the rebuild. Run rosemary search:reindex again.")
        state.rebuilt_through = generation
        state.pending = 0
    return count
