from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask, g, jsonify

from app.features.api_keys.decorators import require_api_key

pytestmark = pytest.mark.unit


@pytest.fixture
def protected_client(monkeypatch):
    app = Flask(__name__)

    # Simulamos el servicio de autenticación.
    service = Mock()
    service.authenticate_key.return_value = None

    monkeypatch.setattr(
        "app.features.api_keys.decorators.ApiKeyService",
        lambda: service,
    )

    # Simulamos el servicio de rate limiting.
    limiter = Mock()
    limiter.consume_request.return_value = {
        "allowed": True,
        "remaining": 2,
        "retry_after": 0,
    }

    monkeypatch.setattr(
        "app.features.api_keys.decorators.ApiKeyRateLimitService",
        lambda: limiter,
    )

    # Endpoint de prueba protegido.
    @app.get("/protected")
    @require_api_key("read:datasets")
    def protected():
        return jsonify({"api_key_id": g.api_key.id})

    return app.test_client(), service


def test_rejects_missing_authorization(protected_client):
    client, service = protected_client

    response = client.get("/protected")

    assert response.status_code == 401
    service.authenticate_key.assert_not_called()


@pytest.mark.parametrize(
    "authorization",
    [
        "Basic abc123",
        "Bearer",
        "Bearer token extra",
    ],
)
def test_rejects_malformed_authorization(protected_client, authorization):
    client, service = protected_client

    response = client.get(
        "/protected",
        headers={"Authorization": authorization},
    )

    assert response.status_code == 401
    service.authenticate_key.assert_not_called()


def test_rejects_invalid_api_key(protected_client):
    client, service = protected_client

    response = client.get(
        "/protected",
        headers={"Authorization": "Bearer ahk_invalid"},
    )

    assert response.status_code == 401
    service.authenticate_key.assert_called_once_with("ahk_invalid")


def test_rejects_insufficient_scope(protected_client):
    client, service = protected_client

    service.authenticate_key.return_value = SimpleNamespace(
        id=1,
        scopes=["read:search"],
    )

    response = client.get(
        "/protected",
        headers={"Authorization": "Bearer ahk_example"},
    )

    assert response.status_code == 403


def test_allows_valid_api_key_with_required_scope(protected_client):
    client, service = protected_client

    service.authenticate_key.return_value = SimpleNamespace(
        id=42,
        scopes=["read:datasets"],
    )

    response = client.get(
        "/protected",
        headers={"Authorization": "Bearer ahk_example"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"api_key_id": 42}
