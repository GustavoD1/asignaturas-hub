from flask import Flask
from flask_login import LoginManager, current_user
from splent_framework.assets.asset_registry import register_asset
from splent_framework.blueprints.base_blueprint import BaseBlueprint

auth_bp = BaseBlueprint("auth", __name__, template_folder="templates")


def init_feature(app: Flask) -> None:
    """Configure Flask-Login when the auth feature is registered.

    Lives here (not in app/__init__.py) so the central app factory stays
    feature-agnostic — login is an auth concern, not a product concern.
    """
    register_asset("js", "auth.assets", subfolder="js", filename="scripts.js")

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"

    @login_manager.user_loader
    def load_user(raw_user_id: str):
        from app import db
        from app.features.auth.models import User
        from app.features.auth.services import UserSessionService

        if not raw_user_id or ":" not in str(raw_user_id):
            return None

        user_id_part, session_token = str(raw_user_id).split(":", 1)
        try:
            user_id = int(user_id_part)
        except ValueError:
            return None

        active_session = UserSessionService().get_by_user_and_token(
            user_id=user_id,
            session_token=session_token,
        )
        if active_session is None:
            return None

        user = db.session.get(User, user_id)
        if user is None:
            return None

        user.session_token = session_token
        return user

    @app.before_request
    def refresh_active_session_timestamp():
        if current_user.is_authenticated:
            token = getattr(current_user, "session_token", None)
            if token:
                from app.features.auth.services import UserSessionService

                UserSessionService().touch_session(token, min_interval_seconds=300)
