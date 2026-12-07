from functools import wraps

from flask import g, jsonify, request

from app.features.api_keys.security import ALLOWED_SCOPES
from app.features.api_keys.services import (
    ApiKeyInactiveError,
    ApiKeyRateLimitService,
    ApiKeyService,
)


def require_api_key(required_scope):
    """Require a valid API key, appropriate scope, and available quota."""
    if required_scope not in ALLOWED_SCOPES:
        raise ValueError("Invalid required API key scope.")

    def decorator(view_function):
        @wraps(view_function)
        def wrapper(*args, **kwargs):
            authorization = request.headers.get("Authorization", "")
            parts = authorization.split()

            if len(parts) != 2 or parts[0].lower() != "bearer":
                return jsonify({"error": "Missing or invalid API key."}), 401

            plain_key = parts[1]

            api_key = ApiKeyService().authenticate_key(plain_key)

            if api_key is None:
                return jsonify({"error": "Missing or invalid API key."}), 401

            if required_scope not in api_key.scopes:
                return jsonify({"error": "Insufficient API key permissions."}), 403

            try:
                rate_limit = ApiKeyRateLimitService().consume_request(api_key.id)
            except ApiKeyInactiveError:
                return jsonify({"error": "Missing or invalid API key."}), 401

            if not rate_limit["allowed"]:
                response = jsonify({"error": "API key rate limit exceeded."})
                response.status_code = 429
                response.headers["Retry-After"] = str(rate_limit["retry_after"])
                return response

            g.api_key = api_key

            return view_function(*args, **kwargs)

        return wrapper

    return decorator
