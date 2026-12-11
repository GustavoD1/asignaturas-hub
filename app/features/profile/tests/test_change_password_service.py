import pytest

from app import db
from app.features.auth.models import User, UserSession
from app.features.auth.services import UserSessionService
from app.features.profile.services import UserProfileService

pytestmark = pytest.mark.service


def _create_user(app, email: str, password: str = "InitialPass123!") -> int:
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        if not user:
            user = User(email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
        return user.id


def test_change_password_service_persists_new_hash_and_keeps_only_current_session(test_client):
    app = test_client.application
    user_a_id = _create_user(app, "svc_pw_owner@example.com", "InitialPass123!")
    user_b_id = _create_user(app, "svc_pw_other@example.com", "OtherPass123!")

    with app.app_context():
        session_service = UserSessionService()
        s_current = session_service.create_session(user_a_id, "Firefox/132.0", "203.0.113.10")
        s_other_1 = session_service.create_session(user_a_id, "Safari/18.0", "198.51.100.11")
        s_other_2 = session_service.create_session(user_a_id, "Chrome/131.0", "198.51.100.12")
        s_user_b = session_service.create_session(user_b_id, "Chrome/131.0", "192.0.2.20")

        current_id = s_current.id
        other_ids = [s_other_1.id, s_other_2.id]
        user_b_session_id = s_user_b.id

        user_a = db.session.get(User, user_a_id)
        user_a.session_token = s_current.session_token

        profile_service = UserProfileService()
        success, error = profile_service.change_password(
            user=user_a,
            current_password="InitialPass123!",
            new_password="UpdatedStrongPass456!",
            user_session_service=session_service,
        )

        assert success is True
        assert error is None

        refreshed_user_a = db.session.get(User, user_a_id)
        assert refreshed_user_a.check_password("UpdatedStrongPass456!") is True
        assert refreshed_user_a.check_password("InitialPass123!") is False

        remaining_a = UserSession.query.filter_by(user_id=user_a_id).all()
        assert [s.id for s in remaining_a] == [current_id]
        for revoked_id in other_ids:
            assert db.session.get(UserSession, revoked_id) is None

        assert db.session.get(UserSession, user_b_session_id) is not None


def test_change_password_service_wrong_current_password_keeps_all_sessions(test_client):
    app = test_client.application
    user_id = _create_user(app, "svc_pw_wrong@example.com", "InitialPass123!")

    with app.app_context():
        session_service = UserSessionService()
        s_current = session_service.create_session(user_id, "Firefox/132.0", "203.0.113.30")
        s_other = session_service.create_session(user_id, "Safari/18.0", "198.51.100.31")

        user = db.session.get(User, user_id)
        user.session_token = s_current.session_token

        profile_service = UserProfileService()
        success, error = profile_service.change_password(
            user=user,
            current_password="WrongPassword999!",
            new_password="UpdatedStrongPass456!",
            user_session_service=session_service,
        )

        assert success is False
        assert error is not None

        refreshed_user = db.session.get(User, user_id)
        assert refreshed_user.check_password("InitialPass123!") is True
        assert refreshed_user.check_password("UpdatedStrongPass456!") is False
        assert db.session.get(UserSession, s_current.id) is not None
        assert db.session.get(UserSession, s_other.id) is not None


def test_change_password_service_rolls_back_password_if_revocation_fails(test_client, monkeypatch):
    app = test_client.application
    user_id = _create_user(app, "svc_pw_rollback@example.com", "InitialPass123!")

    with app.app_context():
        session_service = UserSessionService()
        s_current = session_service.create_session(user_id, "Firefox/132.0", "203.0.113.40")
        s_other = session_service.create_session(user_id, "Safari/18.0", "198.51.100.41")

        def _failing_revoke(*args, **kwargs):
            raise RuntimeError("Simulated revocation error")

        monkeypatch.setattr(session_service, "revoke_other_sessions", _failing_revoke)

        user = db.session.get(User, user_id)
        user.session_token = s_current.session_token

        profile_service = UserProfileService()
        with pytest.raises(RuntimeError, match="Simulated revocation error"):
            profile_service.change_password(
                user=user,
                current_password="InitialPass123!",
                new_password="UpdatedStrongPass456!",
                user_session_service=session_service,
            )

        db.session.expire_all()
        reloaded_user = db.session.get(User, user_id)
        assert reloaded_user.check_password("InitialPass123!") is True
        assert reloaded_user.check_password("UpdatedStrongPass456!") is False
        assert db.session.get(UserSession, s_current.id) is not None
        assert db.session.get(UserSession, s_other.id) is not None
