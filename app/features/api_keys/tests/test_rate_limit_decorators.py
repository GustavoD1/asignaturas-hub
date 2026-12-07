"""Isolated tests for HTTP rate limiting in protected endpoints."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask, jsonify

from app.features.api_keys.decorators import require_api_key
from app.features.api_keys.services import ApiKeyInactiveError

pytestmark = pytest.mark.unit


@pytest.fixture
def protected_api(monkeypatch):
    app = Flask(__name__)

    auth_service = Mock()
    auth_service.authenticate_key.return_value = SimpleNamespace(
        id=42,
        scopes=["read:datasets"],
    )

    rate_service = Mock()
    rate_service.consume_request.return_value = {
        "allowed": True,
        "remaining": 2,
        "retry_after": 0,
    }

    endpoint = Mock()

    monkeypatch.setattr(
        "app.features.api_keys.decorators.ApiKeyService",
        lambda: auth_service,
    )

    monkeypatch.setattr(
        "app.features.api_keys.decorators.ApiKeyRateLimitService",
        lambda: rate_service,
    )

    @app.get("/protected")
    @require_api_key("read:datasets")
    def protected():
        endpoint()
        return jsonify({"message": "Access granted"})

    return app.test_client(), auth_service, rate_service, endpoint


def test_authorized_request_consumes_quota(protected_api):
    client, auth_service, rate_service, endpoint = protected_api

    response = client.get(
        "/protected",
        headers={"Authorization": "Bearer ahk_valid"},
    )

    assert response.status_code == 200
    auth_service.authenticate_key.assert_called_once_with("ahk_valid")
    rate_service.consume_request.assert_called_once_with(42)
    endpoint.assert_called_once()


def test_exceeded_limit_returns_429(protected_api):
    client, _, rate_service, endpoint = protected_api

    rate_service.consume_request.return_value = {
        "allowed": False,
        "remaining": 0,
        "retry_after": 35,
    }

    response = client.get(
        "/protected",
        headers={"Authorization": "Bearer ahk_valid"},
    )

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "35"
    assert response.get_json() == {"error": "API key rate limit exceeded."}

    endpoint.assert_not_called()


def test_invalid_key_does_not_consume_quota(protected_api):
    client, auth_service, rate_service, endpoint = protected_api

    auth_service.authenticate_key.return_value = None

    response = client.get(
        "/protected",
        headers={"Authorization": "Bearer ahk_invalid"},
    )

    assert response.status_code == 401
    rate_service.consume_request.assert_not_called()
    endpoint.assert_not_called()


def test_insufficient_scope_does_not_consume_quota(protected_api):
    client, auth_service, rate_service, endpoint = protected_api

    auth_service.authenticate_key.return_value = SimpleNamespace(
        id=42,
        scopes=["read:search"],
    )

    response = client.get(
        "/protected",
        headers={"Authorization": "Bearer ahk_valid"},
    )

    assert response.status_code == 403
    rate_service.consume_request.assert_not_called()
    endpoint.assert_not_called()


def test_key_revoked_during_rate_limit_check_returns_401(protected_api):
    client, _, rate_service, endpoint = protected_api

    rate_service.consume_request.side_effect = ApiKeyInactiveError("API key not found or revoked.")

    response = client.get(
        "/protected",
        headers={"Authorization": "Bearer ahk_valid"},
    )

    assert response.status_code == 401
    endpoint.assert_not_called()
