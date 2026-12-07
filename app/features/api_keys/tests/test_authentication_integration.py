"""Integration tests for API key authentication and authorization."""

from uuid import uuid4

import pytest
from flask import g, jsonify

from app import db
from app.features.api_keys.decorators import require_api_key
from app.features.api_keys.services import ApiKeyService
from app.features.auth.models import User

pytestmark = pytest.mark.integration


@pytest.fixture
def app_with_db(test_app, clean_database):
    """Use the Flask test application and its isolated database."""
    return test_app


def create_test_api_key(app, scopes=None):
    """Create a real user and API key in the test database."""
    if scopes is None:
        scopes = ["read:datasets"]

    with app.app_context():
        user = User(
            email=f"api-test-{uuid4().hex}@example.com",
            password="test-password",
        )

        db.session.add(user)
        db.session.commit()

        api_key, plain_key = ApiKeyService().create_key(
            user_id=user.id,
            name="Integration test key",
            scopes=scopes,
        )

        return user.id, api_key.id, plain_key


def call_protected_endpoint(app, plain_key=None):
    """Execute a protected view with a real Flask request context."""

    @require_api_key("read:datasets")
    def protected_endpoint():
        return jsonify({"api_key_id": g.api_key.id})

    headers = {}

    if plain_key is not None:
        headers["Authorization"] = f"Bearer {plain_key}"

    with app.test_request_context(
        "/test/protected",
        method="GET",
        headers=headers,
    ):
        response = app.make_response(protected_endpoint())

        return response.status_code, response.get_json()


def test_request_without_api_key(app_with_db):
    status, body = call_protected_endpoint(app_with_db)

    assert status == 401
    assert "error" in body


def test_request_with_unknown_api_key(app_with_db):
    status, body = call_protected_endpoint(
        app_with_db,
        "ahk_nonexistent_key",
    )

    assert status == 401
    assert "error" in body


def test_request_with_revoked_api_key(app_with_db):
    user_id, key_id, plain_key = create_test_api_key(app_with_db)

    with app_with_db.app_context():
        service = ApiKeyService()
        assert service.revoke_key(user_id, key_id) is True

    status, body = call_protected_endpoint(app_with_db, plain_key)

    assert status == 401
    assert "error" in body


def test_request_without_required_scope(app_with_db):
    _, _, plain_key = create_test_api_key(
        app_with_db,
        scopes=["read:search"],
    )

    status, body = call_protected_endpoint(app_with_db, plain_key)

    assert status == 403
    assert "error" in body


def test_request_with_valid_api_key(app_with_db):
    _, key_id, plain_key = create_test_api_key(app_with_db)

    status, body = call_protected_endpoint(app_with_db, plain_key)

    assert status == 200
    assert body == {"api_key_id": key_id}
