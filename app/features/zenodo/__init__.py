from flask import Flask
from splent_framework.assets.asset_registry import register_asset
from splent_framework.blueprints.base_blueprint import BaseBlueprint

zenodo_bp = BaseBlueprint("zenodo", __name__, template_folder="templates")


def init_feature(app: Flask) -> None:
    """Register Zenodo assets and deployment commands."""
    from app.features.zenodo.commands import zenodo_restore_origins

    register_asset("js", "zenodo.assets", subfolder="js", filename="scripts.js")
    app.cli.add_command(zenodo_restore_origins)
