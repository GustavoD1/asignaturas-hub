import click
from flask.cli import with_appcontext


@click.command("search:reindex", help="Rebuild the public dataset search index using this environment's settings.")
@with_appcontext
def search_reindex():
    from app.features.explore.search_sync import rebuild_dataset_index

    try:
        count = rebuild_dataset_index()
    except Exception as error:
        raise click.ClickException(f"Search rebuild failed: {error}") from error
    click.echo(f"Indexed {count} public datasets.")
