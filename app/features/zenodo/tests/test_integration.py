"""HTTP integration tests for zenodo via the Flask test client.

``/zenodo/test`` drives the real Zenodo REST API, so the ``requests`` module used
by the service is patched in every test — no network call is ever made.
"""

import uuid
from unittest.mock import MagicMock, patch

import pytest

from app.features.auth.repositories import UserRepository
from app.features.auth.services import UserSessionService

pytestmark = pytest.mark.integration


def _client_as(app, client, role):
    with app.app_context():
        user_id = UserRepository().create(email=f"{role}-{uuid.uuid4().hex}@example.com", password="1234", role=role).id
        # Trunk's user loader only accepts "<id>:<token>" for a tracked session.
        token = UserSessionService().create_session(user_id=user_id, user_agent="pytest", ip_address="127.0.0.1")
        login_id = f"{user_id}:{token.session_token}"
    with client.session_transaction() as session:
        session["_user_id"] = login_id
        session["_fresh"] = True
    return client


@pytest.fixture
def admin_client(test_app, test_client):
    yield _client_as(test_app, test_client, "admin")
    with test_client.session_transaction() as session:
        session.clear()


def _response(status_code, payload=None):
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = {} if payload is None else payload
    response.content = b""
    return response


def test_index_page_renders(admin_client):
    response = admin_client.get("/zenodo")
    assert response.status_code == 200
    # The feature template is what rendered, not just some base page: it pulls
    # in the zenodo asset bundle served by the blueprint's assets route.
    assert b"/zenodo/js/scripts.js" in response.data


def test_test_endpoint_reports_success_when_the_full_round_trip_works(admin_client, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with patch("app.features.zenodo.services.requests") as requests_mock:
        requests_mock.post.side_effect = [_response(201, {"id": 123}), _response(201, {"id": 1})]
        requests_mock.delete.return_value = _response(204)
        response = admin_client.get("/zenodo/test")

    assert response.status_code == 200
    assert response.get_json() == {"success": True, "messages": []}
    # The deposition created for the probe is removed again.
    assert requests_mock.delete.call_args[0][0].endswith("/123")


def test_test_endpoint_reports_failure_when_the_deposition_cannot_be_created(admin_client, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with patch("app.features.zenodo.services.requests") as requests_mock:
        requests_mock.post.return_value = _response(401)
        response = admin_client.get("/zenodo/test")

    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is False
    assert any("401" in message for message in body["messages"])
    requests_mock.delete.assert_not_called()


def test_test_endpoint_reports_failure_when_the_upload_is_rejected(admin_client, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with patch("app.features.zenodo.services.requests") as requests_mock:
        requests_mock.post.side_effect = [_response(201, {"id": 321}), _response(500)]
        requests_mock.delete.return_value = _response(204)
        response = admin_client.get("/zenodo/test")

    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is False
    assert any("500" in message for message in body["messages"])
    assert requests_mock.delete.call_args[0][0].endswith("/321")


def test_anonymous_callers_are_sent_to_login_and_zenodo_is_never_called(test_client):
    with patch("app.features.zenodo.services.requests") as requests_mock:
        response = test_client.get("/zenodo/test")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    requests_mock.post.assert_not_called()


@pytest.mark.parametrize("role", ["user", "curator"])
def test_non_admins_are_forbidden_and_zenodo_is_never_called(test_app, test_client, role):
    client = _client_as(test_app, test_client, role)
    try:
        with patch("app.features.zenodo.services.requests") as requests_mock:
            assert client.get("/zenodo/test").status_code == 403
            assert client.get("/zenodo").status_code == 403
        requests_mock.post.assert_not_called()
    finally:
        with client.session_transaction() as session:
            session.clear()
