from unittest.mock import MagicMock

import pytest

from app import app
from app.features.profile import forms as profile_forms
from app.features.profile import services as profile_services

pytestmark = pytest.mark.unit


def test_change_password_form_accepts_matching_passwords():
    with app.test_request_context(
        method="POST",
        data={
            "current_password": "OldPassword123!",
            "new_password": "NewStrongPassword123!",
            "confirm_password": "NewStrongPassword123!",
        },
    ):
        form = profile_forms.ChangePasswordForm(meta={"csrf": False})
        assert form.validate() is True


def test_change_password_form_rejects_mismatched_confirmation():
    with app.test_request_context(
        method="POST",
        data={
            "current_password": "OldPassword123!",
            "new_password": "NewStrongPassword123!",
            "confirm_password": "DifferentPassword123!",
        },
    ):
        form = profile_forms.ChangePasswordForm(meta={"csrf": False})
        assert form.validate() is False
        assert "confirm_password" in form.errors


def test_change_password_form_rejects_missing_or_short_fields():
    with app.test_request_context(
        method="POST",
        data={
            "current_password": "",
            "new_password": "123",
            "confirm_password": "123",
        },
    ):
        form = profile_forms.ChangePasswordForm(meta={"csrf": False})
        assert form.validate() is False
        assert "current_password" in form.errors
        assert "new_password" in form.errors


def test_change_password_service_rejects_invalid_current_password_without_mutating():
    user = MagicMock()
    user.id = 7
    user.session_token = "tok_current"
    user.check_password.return_value = False

    session_service = MagicMock()
    db_session = MagicMock()

    service = profile_services.UserProfileService()
    success, error = service.change_password(
        user=user,
        current_password="WrongPassword!",
        new_password="NewStrongPassword123!",
        user_session_service=session_service,
        db_session=db_session,
    )

    assert success is False
    assert error is not None
    user.check_password.assert_called_once_with("WrongPassword!")
    user.set_password.assert_not_called()
    db_session.commit.assert_not_called()
    session_service.revoke_other_sessions.assert_not_called()


def test_change_password_service_updates_password_and_revokes_other_sessions():
    user = MagicMock()
    user.id = 7
    user.session_token = "tok_current"
    user.check_password.return_value = True

    session_service = MagicMock()
    session_service.revoke_other_sessions.return_value = 2
    db_session = MagicMock()

    service = profile_services.UserProfileService()
    success, error = service.change_password(
        user=user,
        current_password="OldPassword123!",
        new_password="NewStrongPassword123!",
        user_session_service=session_service,
        db_session=db_session,
    )

    assert success is True
    assert error is None
    user.check_password.assert_called_once_with("OldPassword123!")
    user.set_password.assert_called_once_with("NewStrongPassword123!")
    session_service.revoke_other_sessions.assert_called_once_with(
        user_id=7,
        current_session_token="tok_current",
        commit=False,
    )
    db_session.commit.assert_called_once()


def test_change_password_service_rolls_back_when_session_revocation_fails():
    user = MagicMock()
    user.id = 7
    user.session_token = "tok_current"
    user.check_password.return_value = True

    session_service = MagicMock()
    session_service.revoke_other_sessions.side_effect = RuntimeError("DB failure")
    db_session = MagicMock()

    service = profile_services.UserProfileService()
    with pytest.raises(RuntimeError, match="DB failure"):
        service.change_password(
            user=user,
            current_password="OldPassword123!",
            new_password="NewStrongPassword123!",
            user_session_service=session_service,
            db_session=db_session,
        )

    db_session.commit.assert_not_called()
    db_session.rollback.assert_called_once()


def test_change_password_service_revokes_all_tracked_sessions_when_current_token_missing():
    user = MagicMock()
    user.id = 7
    user.session_token = None
    user.check_password.return_value = True

    session_service = MagicMock()
    db_session = MagicMock()

    service = profile_services.UserProfileService()
    success, error = service.change_password(
        user=user,
        current_password="OldPassword123!",
        new_password="NewStrongPassword123!",
        user_session_service=session_service,
        db_session=db_session,
    )

    assert success is True
    assert error is None
    session_service.revoke_other_sessions.assert_called_once_with(
        user_id=7,
        current_session_token=None,
        commit=False,
    )
    db_session.commit.assert_called_once()
