import csv

import click
from flask.cli import with_appcontext

from app import db
from app.features.dataset.models import BaseDataset

BACKENDS = {
    "production": "https://zenodo.org/api/deposit/depositions",
    "sandbox": "https://sandbox.zenodo.org/api/deposit/depositions",
    "fakenodo": "http://fakenodo:5000/api/deposit/depositions",
}


def _restore_origin(dataset_id, deposition_id, backend):
    dataset = db.session.get(BaseDataset, dataset_id)
    if dataset is None:
        raise click.ClickException(f"No dataset with ID {dataset_id}.")

    metadata = dataset.ds_meta_data
    if metadata.deposition_id != deposition_id:
        raise click.ClickException("The deposition ID does not match the stored dataset metadata.")

    api_url = BACKENDS[backend]
    if metadata.zenodo_api_url and metadata.zenodo_api_url != api_url:
        raise click.ClickException("The dataset already has a different publishing backend.")

    metadata.zenodo_api_url = api_url


@click.command(
    "zenodo:restore-origin",
    help="Attach an independently verified publishing backend to a legacy dataset.",
)
@click.argument("dataset_id", type=click.IntRange(min=1))
@click.argument("deposition_id", type=click.IntRange(min=1))
@click.argument("backend", type=click.Choice(tuple(BACKENDS)))
@click.option("--verified", is_flag=True, help="Confirm that the original deposition has been verified.")
@with_appcontext
def zenodo_restore_origin(dataset_id, deposition_id, backend, verified):
    if not verified:
        raise click.ClickException("Verify the original deposition before using --verified.")

    _restore_origin(dataset_id, deposition_id, backend)
    db.session.commit()
    click.echo(f"Restored {backend} as the publishing backend for dataset {dataset_id}.")


@click.command(
    "zenodo:restore-origins",
    help="Import verified publishing backends from a CSV after upgrading the database.",
)
@click.argument("manifest", type=click.File("r", encoding="utf-8-sig"))
@click.option("--verified", is_flag=True, help="Confirm that all original depositions have been verified.")
@with_appcontext
def zenodo_restore_origins(manifest, verified):
    if not verified:
        raise click.ClickException("Verify every original deposition before using --verified.")

    reader = csv.reader(manifest, strict=True)
    count = 0

    try:
        if next(reader, None) != ["dataset_id", "deposition_id", "backend"]:
            raise click.ClickException("Expected CSV header: dataset_id,deposition_id,backend.")

        for row in reader:
            if len(row) != 3:
                raise click.ClickException(f"CSV line {reader.line_num}: expected three columns.")

            dataset_id, deposition_id, backend = (value.strip() for value in row)
            try:
                dataset_id = int(dataset_id)
                deposition_id = int(deposition_id)
                if dataset_id < 1 or deposition_id < 1 or backend not in BACKENDS:
                    raise ValueError
            except ValueError as exc:
                raise click.ClickException(f"CSV line {reader.line_num}: invalid ID or backend.") from exc

            try:
                _restore_origin(dataset_id, deposition_id, backend)
            except click.ClickException as exc:
                raise click.ClickException(f"CSV line {reader.line_num}: {exc.message}") from exc
            count += 1

    except csv.Error as exc:
        db.session.rollback()
        raise click.ClickException(f"CSV line {reader.line_num}: {exc}") from exc
    except click.ClickException:
        db.session.rollback()
        raise

    db.session.commit()
    click.echo(f"Restored publishing backends for {count} CSV rows.")
