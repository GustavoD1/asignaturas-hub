from flask import jsonify, request
from flask_login import current_user
from flask_wtf.csrf import generate_csrf, validate_csrf
from wtforms.validators import ValidationError

from app.features.api_keys import api_keys_bp
from app.features.api_keys.services import ApiKeyService


api_key_service = ApiKeyService()


def serialize_api_key(api_key):
    """Return API key metadata without exposing the secret or its hash."""
    return {
        "id": api_key.id,
        "name": api_key.name,
        "scopes": api_key.scopes,
        "created_at": api_key.created_at.isoformat(),
        "revoked_at": (
            api_key.revoked_at.isoformat()
            if api_key.revoked_at is not None
            else None
        ),
    }


@api_keys_bp.before_request
def protect_api_key_management():
    """Require authentication and protect POST requests against CSRF."""
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication required."}), 401

    if request.method == "POST":
        try:
            validate_csrf(request.headers.get("X-CSRFToken"))
        except ValidationError:
            return jsonify({"error": "Invalid CSRF token."}), 400


@api_keys_bp.route("/profile/api-keys", methods=["GET"])
def list_api_keys():
    """List API keys belonging to the authenticated user."""
    api_keys = api_key_service.list_keys(current_user.id)

    response = jsonify({
        "api_keys": [serialize_api_key(key) for key in api_keys],
        "csrf_token": generate_csrf(),
    })

    response.headers["Cache-Control"] = "no-store"

    return response, 200


@api_keys_bp.route("/profile/api-keys", methods=["POST"])
def create_api_key():
    """Create an API key and return its plaintext value once."""
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    try:
        api_key, plain_key = api_key_service.create_key(
            user_id=current_user.id,
            name=data.get("name"),
            scopes=data.get("scopes"),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    response = jsonify({
        "api_key": serialize_api_key(api_key),
        "key": plain_key,
    })

    response.headers["Cache-Control"] = "no-store"

    return response, 201


@api_keys_bp.route(
    "/profile/api-keys/<int:key_id>/revoke",
    methods=["POST"],
)
def revoke_api_key(key_id):
    """Revoke an API key owned by the authenticated user."""
    revoked = api_key_service.revoke_key(
        user_id=current_user.id,
        key_id=key_id,
    )

    if not revoked:
        return jsonify({"error": "API key not found."}), 404

    response = jsonify({
        "message": "API key revoked successfully."
    })

    response.headers["Cache-Control"] = "no-store"

    return response, 200
