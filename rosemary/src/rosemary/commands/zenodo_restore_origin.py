import click
from flask.cli import with_appcontext

from app import db
from app.features.dataset.models import BaseDataset

BACKENDS = {
    "production": "https://zenodo.org/api/deposit/depositions",
    "sandbox": "https://sandbox.zenodo.org/api/deposit/depositions",
    "fakenodo": "http://fakenodo:5000/api/deposit/depositions",
}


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
    db.session.commit()
    click.echo(f"Restored {backend} as the publishing backend for dataset {dataset_id}.")
