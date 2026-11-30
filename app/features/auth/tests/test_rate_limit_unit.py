"""Isolated unit tests for authentication rate limiting (no database)."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from flask import Flask

from app.features.auth.services import AuthRateLimitService

pytestmark = pytest.mark.unit
NOW = datetime(2026, 11, 30, 10, 0, 0)


@pytest.fixture
def service():
    """Bypass repository construction and replace it with a mock."""
    instance = AuthRateLimitService.__new__(AuthRateLimitService)
    instance.repository = Mock()
    return instance


@pytest.fixture
def flask_app():
    app = Flask(__name__)
    app.config.update(AUTH_MAX_ATTEMPTS=3, AUTH_LOCKOUT_SECONDS=60)
    return app


def make_record(attempts=0, window_age=10, blocked_for=None):
    return SimpleNamespace(
        attempts=attempts,
        window_start=NOW - timedelta(seconds=window_age),
        blocked_until=(NOW + timedelta(seconds=blocked_for) if blocked_for is not None else None),
    )


def test_normalize_email_handles_case_whitespace_and_empty_values():
    normalize = AuthRateLimitService.normalize_email
    assert normalize("  Alice@Example.COM  ") == "alice@example.com"
    assert normalize("  ") == ""
    assert normalize(None) == ""


def test_get_client_ip_prefers_forwarded_header_and_falls_back(flask_app):
    with flask_app.test_request_context(
        "/",
        headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.5"},
        environ_base={"REMOTE_ADDR": "127.0.0.1"},
    ):
        assert AuthRateLimitService.get_client_ip() == "203.0.113.10"

    with flask_app.test_request_context("/", environ_base={"REMOTE_ADDR": "198.51.100.7"}):
        assert AuthRateLimitService.get_client_ip() == "198.51.100.7"


def test_retry_after_rounds_up_and_returns_zero_when_expired(service):
    assert service._retry_after(make_record(blocked_for=2.2), NOW) == 3
    assert service._retry_after(make_record(blocked_for=-1), NOW) == 0
    assert service._retry_after(make_record(), NOW) == 0


def test_refresh_expired_lockout_resets_record(service, flask_app):
    record = make_record(attempts=3, window_age=120, blocked_for=-1)
    with flask_app.app_context():
        service._refresh_if_expired(record, NOW)
    assert record.attempts == 0
    assert record.window_start == NOW
    assert record.blocked_until is None
    service.repository.save.assert_called_once_with(record)


def test_active_lockout_is_not_reset(service, flask_app):
    record = make_record(attempts=3, window_age=120, blocked_for=20)
    with flask_app.app_context():
        service._refresh_if_expired(record, NOW)
    assert record.attempts == 3
    assert record.blocked_until == NOW + timedelta(seconds=20)
    service.repository.save.assert_not_called()


def test_check_rate_limit_blocks_when_either_ip_or_email_is_blocked(service, flask_app, monkeypatch):
    monkeypatch.setattr("app.features.auth.services.utc_now_naive", lambda: NOW)
    with flask_app.app_context():
        for blocked_scope in ("ip", "email"):
            records = {
                scope: make_record(
                    attempts=3 if scope == blocked_scope else 0,
                    blocked_for=30 if scope == blocked_scope else None,
                )
                for scope in ("ip", "email")
            }

            def get_record(action, scope, identifier):
                return records[scope]

            service.repository.get_record.side_effect = get_record
            result = service.check_rate_limit(" Alice@Example.com ", "198.51.100.7")
            assert result == {
                "is_blocked": True,
                "retry_after": 30,
                "attempts_left": 0,
            }


def test_record_attempt_blocks_exactly_at_configured_threshold(service, flask_app, monkeypatch):
    monkeypatch.setattr("app.features.auth.services.utc_now_naive", lambda: NOW)
    records = {"ip": make_record(attempts=2), "email": make_record(attempts=2)}

    def get_or_create(action, scope, identifier):
        return records[scope]

    service.repository.get_or_create.side_effect = get_or_create
    with flask_app.app_context():
        result = service.record_attempt(" ALICE@example.com ", "198.51.100.7")
    assert result == {"is_blocked": True, "retry_after": 60, "attempts_left": 0}
    for record in records.values():
        assert record.attempts == 3
        assert record.blocked_until == NOW + timedelta(seconds=60)
    assert service.repository.save.call_count == 2


def test_reset_rate_limit_clears_email_and_ip_entries(service):
    service.reset_rate_limit("  ALICE@Example.com ", "198.51.100.7")
    service.repository.delete_record.assert_has_calls(
        [
            call("login", "email", "alice@example.com"),
            call("login", "ip", "198.51.100.7"),
        ]
    )
    assert service.repository.delete_record.call_count == 2
