from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.features.auth.models import User, UserSession
from app.features.auth.services import UserSessionService

pytestmark = pytest.mark.service


def _create_user(email):
    user = User.query.filter_by(email=email).first()
    if user:
        return user
    user = User(email=email)
    user.set_password("StrongPass123!")
    db.session.add(user)
    db.session.commit()
    return user


def test_create_and_list_user_sessions(test_client):
    with test_client.application.app_context():
        service = UserSessionService()
        user_a = _create_user("alice@example.com")
        user_b = _create_user("bob@example.com")

        s1 = service.create_session(
            user_id=user_a.id,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Firefox/132.0",
            ip_address="203.0.113.1",
        )
        s2 = service.create_session(
            user_id=user_a.id,
            user_agent="Mozilla/5.0 (X11; Linux x86_64) Chrome/131.0.0.0",
            ip_address="203.0.113.2",
        )
        service.create_session(
            user_id=user_b.id,
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X) Safari/18.0",
            ip_address="203.0.113.3",
        )

        alice_sessions = service.get_user_sessions(user_a.id)
        tokens = {s.session_token for s in alice_sessions}

        assert len(alice_sessions) == 2
        assert tokens == {s1.session_token, s2.session_token}


def test_revoke_single_session_enforces_ownership(test_client):
    with test_client.application.app_context():
        service = UserSessionService()
        user_a = _create_user("owner@example.com")
        user_b = _create_user("attacker@example.com")

        target = service.create_session(
            user_id=user_a.id,
            user_agent="Chrome/131.0",
            ip_address="203.0.113.10",
        )
        target_id = target.id

        # User B must not be able to revoke User A's session
        assert service.revoke_session(session_id=target_id, user_id=user_b.id) is False
        assert db.session.get(UserSession, target_id) is not None

        # User A can revoke their own session
        assert service.revoke_session(session_id=target_id, user_id=user_a.id) is True
        assert db.session.get(UserSession, target_id) is None


def test_revoke_other_sessions_keeps_current_only(test_client):
    with test_client.application.app_context():
        service = UserSessionService()
        user = _create_user("multi_device@example.com")

        current = service.create_session(user.id, "Chrome/131.0", "203.0.113.10")
        other_1 = service.create_session(user.id, "Firefox/132.0", "203.0.113.11")
        other_2 = service.create_session(user.id, "Safari/18.0", "203.0.113.12")

        current_token = current.session_token
        other_1_id = other_1.id
        other_2_id = other_2.id

        revoked_count = service.revoke_other_sessions(
            user_id=user.id,
            current_session_token=current_token,
        )

        assert revoked_count == 2
        remaining = service.get_user_sessions(user.id)
        assert [s.session_token for s in remaining] == [current_token]
        assert db.session.get(UserSession, other_1_id) is None
        assert db.session.get(UserSession, other_2_id) is None


def test_touch_session_throttles_database_writes(test_client):
    with test_client.application.app_context():
        service = UserSessionService()
        user = _create_user("throttle@example.com")
        session_row = service.create_session(user.id, "Chrome/131.0", "203.0.113.20")

        # Simulate a recent timestamp 30 seconds ago (within 300s throttle window)
        recent_time = (
            datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
            - timedelta(seconds=30)
        )
        session_row.last_active_at = recent_time
        db.session.commit()

        updated_within_window = service.touch_session(
            session_row.session_token,
            min_interval_seconds=300,
        )
        db.session.refresh(session_row)
        assert updated_within_window is False
        assert session_row.last_active_at == recent_time

        # Simulate an older timestamp 10 minutes ago (outside 300s throttle window)
        stale_time = (
            datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
            - timedelta(minutes=10)
        )
        session_row.last_active_at = stale_time
        db.session.commit()

        updated_after_window = service.touch_session(
            session_row.session_token,
            min_interval_seconds=300,
        )
        db.session.refresh(session_row)
        assert updated_after_window is True
        assert session_row.last_active_at > stale_time
