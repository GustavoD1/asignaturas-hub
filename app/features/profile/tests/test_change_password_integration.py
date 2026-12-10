import re

import pytest
from flask import session as flask_session
from flask_wtf.csrf import generate_csrf

from app import db
from app.features.auth.models import User, UserSession
from app.features.auth.services import UserSessionService

pytestmark = pytest.mark.integration

CHANGE_PASSWORD_URL = "/profile/change-password"
PROFILE_SUMMARY_URL = "/profile/summary"
PROTECTED_URL = "/dataset/upload"


def _create_user(app, email: str, password: str = "StrongPass123!") -> int:
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        if not user:
            user = User(email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
        return user.id


def _extract_csrf_token(html: str) -> str:
    patterns = [
        r'name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']',
        r'value=["\']([^"\']+)["\'][^>]*name=["\']csrf_token["\']',
    ]
    for pattern in patterns:
        match = re.search(pattern, html)
        if match:
            return match.group(1)
    raise AssertionError("Could not find hidden csrf_token input in response HTML")


def _generate_client_csrf(app, client) -> str:
    with app.test_request_context():
        token = generate_csrf()
        raw_token = flask_session["csrf_token"]
    with client.session_transaction() as client_session:
        client_session["csrf_token"] = raw_token
    return token


def _get_change_password_csrf_token(client) -> str:
    page_resp = client.get(CHANGE_PASSWORD_URL, follow_redirects=False)
    assert page_resp.status_code == 200
    return _extract_csrf_token(page_resp.get_data(as_text=True))


def _login_client(
    client,
    email: str,
    password: str = "StrongPass123!",
    user_agent: str = "Chrome/131.0",
    ip: str = "203.0.113.10",
):
    response = client.post(
        "/login",
        data={"email": email, "password": password, "remember": "y"},
        headers={"User-Agent": user_agent, "X-Forwarded-For": ip},
        follow_redirects=False,
    )
    assert response.status_code in (200, 302)


def test_unauthenticated_user_cannot_access_change_password(test_client):
    app = test_client.application
    csrf_token = _generate_client_csrf(app, test_client)

    get_resp = test_client.get(CHANGE_PASSWORD_URL, follow_redirects=False)
    assert get_resp.status_code in (302, 401)
    if get_resp.status_code == 302:
        assert "/login" in get_resp.headers["Location"]

    post_resp = test_client.post(
        CHANGE_PASSWORD_URL,
        data={
            "csrf_token": csrf_token,
            "current_password": "StrongPass123!",
            "new_password": "NewStrongPass456!",
            "confirm_password": "NewStrongPass456!",
        },
        follow_redirects=False,
    )
    assert post_resp.status_code in (302, 401)
    if post_resp.status_code == 302:
        assert "/login" in post_resp.headers["Location"]


def test_profile_renders_change_password_page_and_navigation_link(test_client):
    app = test_client.application
    _create_user(app, "pw_view@example.com")
    _login_client(test_client, "pw_view@example.com")

    summary_resp = test_client.get(PROFILE_SUMMARY_URL, follow_redirects=False)
    assert summary_resp.status_code == 200
    assert CHANGE_PASSWORD_URL in summary_resp.get_data(as_text=True)

    page_resp = test_client.get(CHANGE_PASSWORD_URL, follow_redirects=False)
    assert page_resp.status_code == 200
    html = page_resp.get_data(as_text=True)

    assert 'name="current_password"' in html
    assert 'name="new_password"' in html
    assert 'name="confirm_password"' in html
    assert _extract_csrf_token(html)


def test_change_password_requires_csrf_token(test_client):
    app = test_client.application
    user_id = _create_user(app, "pw_csrf@example.com", "StrongPass123!")

    with app.app_context():
        other_session = UserSessionService().create_session(user_id, "Safari/18.0", "198.51.100.41")
        other_session_id = other_session.id

    _login_client(test_client, "pw_csrf@example.com", "StrongPass123!")

    response = test_client.post(
        CHANGE_PASSWORD_URL,
        data={
            "current_password": "StrongPass123!",
            "new_password": "NewStrongPass456!",
            "confirm_password": "NewStrongPass456!",
        },
        follow_redirects=False,
    )
    assert response.status_code == 400

    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.check_password("StrongPass123!") is True
        assert db.session.get(UserSession, other_session_id) is not None


def test_change_password_rejects_wrong_current_password_and_keeps_sessions(test_client):
    app = test_client.application
    user_id = _create_user(app, "pw_wrong_curr@example.com", "StrongPass123!")

    with app.app_context():
        other_session = UserSessionService().create_session(user_id, "Safari/18.0", "198.51.100.42")
        other_session_id = other_session.id

    _login_client(test_client, "pw_wrong_curr@example.com", "StrongPass123!")
    csrf_token = _get_change_password_csrf_token(test_client)

    response = test_client.post(
        CHANGE_PASSWORD_URL,
        data={
            "csrf_token": csrf_token,
            "current_password": "WrongCurrentPassword!",
            "new_password": "NewStrongPass456!",
            "confirm_password": "NewStrongPass456!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True).lower()
    assert "incorrect" in html or "invalid" in html or "wrong" in html

    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.check_password("StrongPass123!") is True
        assert user.check_password("NewStrongPass456!") is False
        assert db.session.get(UserSession, other_session_id) is not None


def test_change_password_rejects_mismatched_confirmation_and_keeps_sessions(test_client):
    app = test_client.application
    user_id = _create_user(app, "pw_mismatch@example.com", "StrongPass123!")

    with app.app_context():
        other_session = UserSessionService().create_session(user_id, "Safari/18.0", "198.51.100.43")
        other_session_id = other_session.id

    _login_client(test_client, "pw_mismatch@example.com", "StrongPass123!")
    csrf_token = _get_change_password_csrf_token(test_client)

    response = test_client.post(
        CHANGE_PASSWORD_URL,
        data={
            "csrf_token": csrf_token,
            "current_password": "StrongPass123!",
            "new_password": "NewStrongPass456!",
            "confirm_password": "CompletelyDifferent789!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True).lower()
    assert "match" in html

    with app.app_context():
        user = db.session.get(User, user_id)
        assert user.check_password("StrongPass123!") is True
        assert user.check_password("NewStrongPass456!") is False
        assert db.session.get(UserSession, other_session_id) is not None


def test_change_password_updates_credentials_and_revokes_other_sessions_only(test_client):
    app = test_client.application
    user_a_id = _create_user(app, "pw_success_a@example.com", "StrongPass123!")
    user_b_id = _create_user(app, "pw_success_b@example.com", "OtherPass123!")

    with app.app_context():
        service = UserSessionService()
        other_1 = service.create_session(user_a_id, "Safari/18.0", "198.51.100.51")
        other_2 = service.create_session(user_a_id, "Edge/131.0", "198.51.100.52")
        user_b_session = service.create_session(user_b_id, "Chrome/131.0", "192.0.2.53")
        other_1_id = other_1.id
        other_2_id = other_2.id
        user_b_session_id = user_b_session.id

    owner_client = app.test_client()
    _login_client(owner_client, "pw_success_a@example.com", "StrongPass123!")

    with app.app_context():
        current_session = UserSession.query.filter(
            UserSession.user_id == user_a_id,
            UserSession.id.notin_([other_1_id, other_2_id]),
        ).first()
        current_id = current_session.id

    csrf_token = _get_change_password_csrf_token(owner_client)

    response = owner_client.post(
        CHANGE_PASSWORD_URL,
        data={
            "csrf_token": csrf_token,
            "current_password": "StrongPass123!",
            "new_password": "BrandNewPassword789!",
            "confirm_password": "BrandNewPassword789!",
        },
        follow_redirects=False,
    )
    assert response.status_code in (200, 302)

    with app.app_context():
        user_a = db.session.get(User, user_a_id)
        assert user_a.check_password("BrandNewPassword789!") is True
        assert user_a.check_password("StrongPass123!") is False

        remaining_a = UserSession.query.filter_by(user_id=user_a_id).all()
        assert [s.id for s in remaining_a] == [current_id]
        assert db.session.get(UserSession, other_1_id) is None
        assert db.session.get(UserSession, other_2_id) is None
        assert db.session.get(UserSession, user_b_session_id) is not None

    # Current session remains logged in on protected pages
    assert owner_client.get(PROTECTED_URL, follow_redirects=False).status_code == 200

    # A fresh client is rejected with the old password and can log in with the new password
    fresh_client = app.test_client()
    old_login_resp = fresh_client.post(
        "/login",
        data={"email": "pw_success_a@example.com", "password": "StrongPass123!"},
        follow_redirects=False,
    )
    assert old_login_resp.status_code == 200
    assert fresh_client.get(PROTECTED_URL, follow_redirects=False).status_code in (302, 401)

    _login_client(fresh_client, "pw_success_a@example.com", "BrandNewPassword789!")
    assert fresh_client.get(PROTECTED_URL, follow_redirects=False).status_code == 200


def test_password_change_invalidates_other_devices_and_remember_cookies(test_client):
    app = test_client.application
    user_id = _create_user(app, "pw_multidevice@example.com", "StrongPass123!")

    device_a = app.test_client()
    device_b = app.test_client()

    _login_client(
        device_a,
        "pw_multidevice@example.com",
        "StrongPass123!",
        user_agent="Firefox/132.0",
        ip="203.0.113.81",
    )
    with app.app_context():
        session_a_id = UserSession.query.filter_by(user_id=user_id).first().id

    _login_client(
        device_b,
        "pw_multidevice@example.com",
        "StrongPass123!",
        user_agent="Chrome/131.0",
        ip="203.0.113.82",
    )
    with app.app_context():
        session_b = UserSession.query.filter(
            UserSession.user_id == user_id,
            UserSession.id != session_a_id,
        ).first()
        assert session_b is not None

    # Capture Device B's remember_token BEFORE Device A changes the password
    remember_cookie = device_b.get_cookie("remember_token")
    assert remember_cookie is not None
    saved_remember_token = remember_cookie.value
    assert saved_remember_token

    # Sanity check: before password change, a fresh client with ONLY remember_token can access protected pages
    pre_change_client = app.test_client()
    pre_change_client.set_cookie("remember_token", saved_remember_token)
    assert pre_change_client.get(PROTECTED_URL, follow_redirects=False).status_code == 200

    # Device A changes the account password
    csrf_token = _get_change_password_csrf_token(device_a)
    change_resp = device_a.post(
        CHANGE_PASSWORD_URL,
        data={
            "csrf_token": csrf_token,
            "current_password": "StrongPass123!",
            "new_password": "RotatedStrongPass999!",
            "confirm_password": "RotatedStrongPass999!",
        },
        follow_redirects=False,
    )
    assert change_resp.status_code in (200, 302)

    # 1. Device B is immediately rejected using its active session cookie
    rejected_session = device_b.get(PROTECTED_URL, follow_redirects=False)
    assert rejected_session.status_code in (302, 401)
    if rejected_session.status_code == 302:
        assert "/login" in rejected_session.headers["Location"]

    # 2. A brand-new independent client presenting the saved remember_token cookie is also rejected
    independent_client = app.test_client()
    independent_client.set_cookie("remember_token", saved_remember_token)
    rejected_remember = independent_client.get(PROTECTED_URL, follow_redirects=False)
    assert rejected_remember.status_code in (302, 401)
    if rejected_remember.status_code == 302:
        assert "/login" in rejected_remember.headers["Location"]

    # 3. Device A remains authenticated
    assert device_a.get(PROTECTED_URL, follow_redirects=False).status_code == 200
