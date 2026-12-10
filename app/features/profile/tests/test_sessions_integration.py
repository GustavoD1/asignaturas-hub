import re

import pytest
from flask import session as flask_session
from flask_wtf.csrf import generate_csrf

from app import db
from app.features.auth.models import User, UserSession
from app.features.auth.services import UserSessionService

pytestmark = pytest.mark.integration

SESSIONS_URL = "/profile/sessions"
REVOKE_ONE_URL = "/profile/sessions/{session_id}/revoke"
REVOKE_OTHERS_URL = "/profile/sessions/revoke-others"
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


def _login_client(
    client, email: str, password: str = "StrongPass123!", user_agent: str = "Chrome/131.0", ip: str = "203.0.113.10"
):
    response = client.post(
        "/login",
        data={"email": email, "password": password, "remember": "y"},
        headers={"User-Agent": user_agent, "X-Forwarded-For": ip},
        follow_redirects=False,
    )
    assert response.status_code in (200, 302)


def _generate_client_csrf(app, client) -> str:
    with app.test_request_context():
        token = generate_csrf()
        raw_token = flask_session["csrf_token"]
    with client.session_transaction() as client_session:
        client_session["csrf_token"] = raw_token
    return token


def _get_sessions_csrf_token(client) -> str:
    page_resp = client.get(SESSIONS_URL, follow_redirects=False)
    assert page_resp.status_code == 200
    return _extract_csrf_token(page_resp.get_data(as_text=True))


def test_unauthenticated_user_cannot_access_profile_sessions(test_client):
    app = test_client.application
    victim_id = _create_user(app, "unauth_victim@example.com")

    with app.app_context():
        victim_session = UserSessionService().create_session(
            user_id=victim_id,
            user_agent="Chrome/131.0",
            ip_address="203.0.113.15",
        )
        victim_session_id = victim_session.id

    # Fetch a valid CSRF token from the public login page so we test @login_required, not just CSRF
    csrf_token = _generate_client_csrf(app, test_client)

    # 1. Cannot view the sessions page
    get_resp = test_client.get(SESSIONS_URL, follow_redirects=False)
    assert get_resp.status_code in (302, 401)
    if get_resp.status_code == 302:
        assert "/login" in get_resp.headers["Location"]

    # 2. Cannot revoke a specific session even with a valid CSRF token
    revoke_one_resp = test_client.post(
        REVOKE_ONE_URL.format(session_id=victim_session_id),
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert revoke_one_resp.status_code in (302, 401)
    if revoke_one_resp.status_code == 302:
        assert "/login" in revoke_one_resp.headers["Location"]

    # 3. Cannot revoke all other sessions even with a valid CSRF token
    revoke_others_resp = test_client.post(
        REVOKE_OTHERS_URL,
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert revoke_others_resp.status_code in (302, 401)
    if revoke_others_resp.status_code == 302:
        assert "/login" in revoke_others_resp.headers["Location"]

    # Confirm the victim's session still exists in the database
    with app.app_context():
        assert db.session.get(UserSession, victim_session_id) is not None


def test_profile_lists_active_sessions_and_marks_current(test_client):
    app = test_client.application
    user_a_id = _create_user(app, "sessions_owner@example.com")
    user_b_id = _create_user(app, "sessions_other@example.com")

    with app.app_context():
        service = UserSessionService()
        secondary_session = service.create_session(
            user_id=user_a_id,
            user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1",
            ip_address="198.51.100.22",
        )
        other_user_session = service.create_session(
            user_id=user_b_id,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Edge/131.0",
            ip_address="192.0.2.99",
        )
        secondary_id = secondary_session.id
        other_user_ip = other_user_session.ip_address

    _login_client(
        test_client,
        email="sessions_owner@example.com",
        user_agent="Mozilla/5.0 (X11; Linux x86_64) Firefox/132.0",
        ip="203.0.113.50",
    )

    with app.app_context():
        all_a_sessions = UserSession.query.filter_by(user_id=user_a_id).all()
        assert len(all_a_sessions) == 2
        current_session = next(s for s in all_a_sessions if s.id != secondary_id)
        current_id = current_session.id

    response = test_client.get(SESSIONS_URL, follow_redirects=False)
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    # Both of User A's sessions (device + IP) are shown; User B's session is hidden
    assert "Firefox on Linux" in html
    assert "203.0.113.50" in html
    assert "Safari on iPhone" in html
    assert "198.51.100.22" in html
    assert other_user_ip not in html

    # Current session is highlighted and has no Close button; secondary session has a Close action
    assert "current" in html.lower()
    assert REVOKE_ONE_URL.format(session_id=secondary_id) in html
    assert REVOKE_ONE_URL.format(session_id=current_id) not in html
    assert REVOKE_OTHERS_URL in html


def test_close_single_session_requires_csrf_token(test_client):
    app = test_client.application
    user_id = _create_user(app, "csrf_one@example.com")

    with app.app_context():
        target = UserSessionService().create_session(user_id, "Safari/18.0", "198.51.100.30")
        target_id = target.id

    _login_client(test_client, "csrf_one@example.com")

    response = test_client.post(
        REVOKE_ONE_URL.format(session_id=target_id),
        data={},
        follow_redirects=False,
    )
    assert response.status_code == 400

    with app.app_context():
        assert db.session.get(UserSession, target_id) is not None


def test_user_cannot_close_another_users_session(test_client):
    app = test_client.application
    attacker_id = _create_user(app, "attacker_sessions@example.com")
    victim_id = _create_user(app, "victim_sessions@example.com")

    with app.app_context():
        victim_session = UserSessionService().create_session(victim_id, "Chrome/131.0", "198.51.100.40")
        victim_session_id = victim_session.id

    _login_client(test_client, "attacker_sessions@example.com")
    csrf_token = _get_sessions_csrf_token(test_client)

    response = test_client.post(
        REVOKE_ONE_URL.format(session_id=victim_session_id),
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert response.status_code in (302, 403, 404)

    with app.app_context():
        assert attacker_id != victim_id
        assert db.session.get(UserSession, victim_session_id) is not None


def test_user_cannot_close_current_session_via_single_close_endpoint(test_client):
    app = test_client.application
    user_id = _create_user(app, "self_close@example.com")

    _login_client(test_client, "self_close@example.com")

    with app.app_context():
        current_session = UserSession.query.filter_by(user_id=user_id).first()
        current_id = current_session.id

    csrf_token = _get_sessions_csrf_token(test_client)

    response = test_client.post(
        REVOKE_ONE_URL.format(session_id=current_id),
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert response.status_code in (302, 400, 403)

    with app.app_context():
        assert db.session.get(UserSession, current_id) is not None


def test_close_single_session_revokes_only_target_and_keeps_current(test_client):
    app = test_client.application
    user_id = _create_user(app, "close_one@example.com")

    with app.app_context():
        service = UserSessionService()
        s_target = service.create_session(user_id, "Safari/18.0", "198.51.100.51")
        s_keep = service.create_session(user_id, "Edge/131.0", "198.51.100.52")
        target_id = s_target.id
        keep_id = s_keep.id

    _login_client(test_client, "close_one@example.com")

    with app.app_context():
        current = UserSession.query.filter(
            UserSession.user_id == user_id,
            UserSession.id.notin_([target_id, keep_id]),
        ).first()
        current_id = current.id

    csrf_token = _get_sessions_csrf_token(test_client)

    close_resp = test_client.post(
        REVOKE_ONE_URL.format(session_id=target_id),
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert close_resp.status_code in (200, 302)

    with app.app_context():
        assert db.session.get(UserSession, target_id) is None
        assert db.session.get(UserSession, keep_id) is not None
        assert db.session.get(UserSession, current_id) is not None

    # Current session remains authenticated
    assert test_client.get(SESSIONS_URL).status_code == 200


def test_close_all_other_sessions_requires_csrf_and_keeps_current_only(test_client):
    app = test_client.application
    user_a_id = _create_user(app, "close_all_a@example.com")
    user_b_id = _create_user(app, "close_all_b@example.com")

    with app.app_context():
        service = UserSessionService()
        other_1 = service.create_session(user_a_id, "Safari/18.0", "198.51.100.61")
        other_2 = service.create_session(user_a_id, "Edge/131.0", "198.51.100.62")
        user_b_session = service.create_session(user_b_id, "Chrome/131.0", "198.51.100.63")
        other_1_id = other_1.id
        other_2_id = other_2.id
        user_b_session_id = user_b_session.id

    _login_client(test_client, "close_all_a@example.com")

    with app.app_context():
        current = UserSession.query.filter(
            UserSession.user_id == user_a_id,
            UserSession.id.notin_([other_1_id, other_2_id]),
        ).first()
        current_id = current.id

    # 1. Missing CSRF token must fail
    no_csrf_resp = test_client.post(REVOKE_OTHERS_URL, data={}, follow_redirects=False)
    assert no_csrf_resp.status_code == 400
    with app.app_context():
        assert UserSession.query.filter_by(user_id=user_a_id).count() == 3

    # 2. Valid CSRF token revokes all other sessions for User A, keeps current and User B's session
    page_resp = test_client.get(SESSIONS_URL)
    csrf_token = _extract_csrf_token(page_resp.get_data(as_text=True))

    revoke_resp = test_client.post(
        REVOKE_OTHERS_URL,
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert revoke_resp.status_code in (200, 302)

    with app.app_context():
        remaining = UserSession.query.filter_by(user_id=user_a_id).all()
        assert [s.id for s in remaining] == [current_id]
        assert db.session.get(UserSession, user_b_session_id) is not None

    assert test_client.get(SESSIONS_URL).status_code == 200


def test_closed_session_and_remember_cookie_rejected_on_protected_pages(test_client):
    app = test_client.application
    user_id = _create_user(app, "two_devices@example.com")

    device_a = app.test_client()
    device_b = app.test_client()

    _login_client(device_a, "two_devices@example.com", user_agent="Firefox/132.0", ip="203.0.113.71")
    with app.app_context():
        session_a_id = UserSession.query.filter_by(user_id=user_id).first().id

    _login_client(device_b, "two_devices@example.com", user_agent="Chrome/131.0", ip="203.0.113.72")
    with app.app_context():
        session_b = UserSession.query.filter(
            UserSession.user_id == user_id,
            UserSession.id != session_a_id,
        ).first()
        session_b_id = session_b.id

    # Capture Device B's remember_token BEFORE revoking the session
    remember_cookie = device_b.get_cookie("remember_token")
    assert remember_cookie is not None
    saved_remember_token = remember_cookie.value
    assert saved_remember_token

    # Sanity check: before revocation, a fresh client with ONLY remember_token can access protected pages
    pre_revoke_client = app.test_client()
    pre_revoke_client.set_cookie("remember_token", saved_remember_token)
    assert pre_revoke_client.get(PROTECTED_URL, follow_redirects=False).status_code == 200

    # Device A closes Device B's session from the profile page
    csrf_token = _get_sessions_csrf_token(device_a)
    close_resp = device_a.post(
        REVOKE_ONE_URL.format(session_id=session_b_id),
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert close_resp.status_code in (200, 302)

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
