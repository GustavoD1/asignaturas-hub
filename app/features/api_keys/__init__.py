from splent_framework.blueprints.base_blueprint import BaseBlueprint

api_keys_bp = BaseBlueprint(
    "api_keys",
    __name__,
    template_folder="templates",
    static_folder="assets",
    static_url_path="/api-keys-assets",
)
