from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.features.auth.models import User, UserSession
from app.features.auth.services import UserSessionService

pytestmark = pytest.mark.integration

PROTECTED_URL = "/dataset/upload"


def _create_user(app, email="integration_user@example.com", password="StrongPass123!"):
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        if not user:
            user = User(email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
        return user.id


def test_login_creates_user_session_with_metadata(test_client):
    user_id = _create_user(test_client.application, "login_meta@example.com")

    response = test_client.post(
        "/login",
        data={
            "email": "login_meta@example.com",
            "password": "StrongPass123!",
            "remember": "y",
        },
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Firefox/132.0",
            "X-Forwarded-For": "198.51.100.55, 10.0.0.1",
        },
        follow_redirects=False,
    )

    assert response.status_code in (200, 302)
    with test_client.application.app_context():
        sessions = UserSession.query.filter_by(user_id=user_id).all()
        assert len(sessions) == 1
        assert sessions[0].ip_address == "198.51.100.55"
        assert "firefox" in sessions[0].device_info.lower()
        assert sessions[0].created_at is not None
        assert sessions[0].last_active_at is not None


def test_signup_creates_user_session(test_client):
    response = test_client.post(
        "/signup/",
        data={
            "email": "new_signup@example.com",
            "password": "StrongPass123!",
            "name": "Test",
            "surname": "User",
        },
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0",
            "X-Forwarded-For": "203.0.113.88",
        },
        follow_redirects=False,
    )

    assert response.status_code in (200, 302, 303)
    with test_client.application.app_context():
        user = User.query.filter_by(email="new_signup@example.com").first()
        assert user is not None

        sessions = UserSession.query.filter_by(user_id=user.id).all()
        assert len(sessions) == 1
        assert sessions[0].ip_address == "203.0.113.88"


def test_logout_deletes_only_current_user_session(test_client):
    user_id = _create_user(test_client.application, "logout_user@example.com")

    with test_client.application.app_context():
        other_session = UserSessionService().create_session(
            user_id=user_id,
            user_agent="Safari/18.0",
            ip_address="203.0.113.99",
        )
        other_session_id = other_session.id

    test_client.post(
        "/login",
        data={"email": "logout_user@example.com", "password": "StrongPass123!"},
        follow_redirects=False,
    )
    with test_client.application.app_context():
        assert UserSession.query.filter_by(user_id=user_id).count() == 2

    test_client.get("/logout", follow_redirects=False)

    with test_client.application.app_context():
        remaining = UserSession.query.filter_by(user_id=user_id).all()
        assert len(remaining) == 1
        assert remaining[0].id == other_session_id


def test_revoked_session_and_remember_cookie_rejected_immediately(test_client):
    user_id = _create_user(test_client.application, "revoke_cookie@example.com")

    test_client.post(
        "/login",
        data={
            "email": "revoke_cookie@example.com",
            "password": "StrongPass123!",
            "remember": "y",
        },
        follow_redirects=False,
    )

    # Confirm protected page is accessible while session is active
    active_resp = test_client.get(PROTECTED_URL, follow_redirects=False)
    assert active_resp.status_code == 200

    # Revoke the session in the database (simulating closing it from another device)
    with test_client.application.app_context():
        session_row = UserSession.query.filter_by(user_id=user_id).first()
        assert session_row is not None
        UserSessionService().revoke_session(session_row.id, user_id)

    # 1. Request using the existing session cookie must be rejected immediately
    rejected_session_resp = test_client.get(PROTECTED_URL, follow_redirects=False)
    assert rejected_session_resp.status_code in (302, 401)
    if rejected_session_resp.status_code == 302:
        assert "/login" in rejected_session_resp.headers["Location"]

    # 2. Request using ONLY the remember_token cookie (session cookie cleared)
    #    must also be rejected immediately without re-authenticating the user
    test_client.delete_cookie("session")
    rejected_remember_resp = test_client.get(PROTECTED_URL, follow_redirects=False)
    assert rejected_remember_resp.status_code in (302, 401)
    if rejected_remember_resp.status_code == 302:
        assert "/login" in rejected_remember_resp.headers["Location"]


def test_before_request_updates_last_active_at_when_stale(test_client):
    user_id = _create_user(test_client.application, "active_hook@example.com")

    test_client.post(
        "/login",
        data={"email": "active_hook@example.com", "password": "StrongPass123!"},
        follow_redirects=False,
    )

    stale_time = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=10)
    with test_client.application.app_context():
        session_row = UserSession.query.filter_by(user_id=user_id).first()
        session_id = session_row.id
        session_row.last_active_at = stale_time
        db.session.commit()

    resp = test_client.get(PROTECTED_URL, follow_redirects=False)
    assert resp.status_code == 200

    with test_client.application.app_context():
        refreshed = db.session.get(UserSession, session_id)
        assert refreshed.last_active_at > stale_time
