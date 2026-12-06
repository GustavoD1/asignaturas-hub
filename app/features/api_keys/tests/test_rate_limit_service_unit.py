"""Unit tests for API key rate limiting."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask

from app.features.api_keys.services import ApiKeyRateLimitService

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 6, 18, 0, 0)


@pytest.fixture
def flask_app():
    app = Flask(__name__)
    app.config.update(
        API_KEY_RATE_LIMIT_MAX_REQUESTS=3,
        API_KEY_RATE_LIMIT_WINDOW_SECONDS=60,
    )
    return app


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(
        "app.features.api_keys.services.utc_now_naive",
        lambda: NOW,
    )

    instance = ApiKeyRateLimitService.__new__(ApiKeyRateLimitService)

    instance.repository = Mock()
    instance.repository.lock_api_key.return_value = SimpleNamespace(revoked_at=None)

    return instance


def make_counter(request_count, seconds_ago=10):
    return SimpleNamespace(
        request_count=request_count,
        window_start=NOW - timedelta(seconds=seconds_ago),
    )


def test_first_request_creates_counter(service, flask_app):
    counter = make_counter(0, seconds_ago=0)

    service.repository.get_counter_for_update.return_value = None
    service.repository.create_counter.return_value = counter

    with flask_app.app_context():
        result = service.consume_request(1)

    assert result == {
        "allowed": True,
        "remaining": 2,
        "retry_after": 0,
    }

    assert counter.request_count == 1

    service.repository.create_counter.assert_called_once_with(1, NOW)
    service.repository.session.commit.assert_called_once()


def test_last_available_request_is_allowed(service, flask_app):
    counter = make_counter(request_count=2)

    service.repository.get_counter_for_update.return_value = counter

    with flask_app.app_context():
        result = service.consume_request(1)

    assert result["allowed"] is True
    assert result["remaining"] == 0
    assert counter.request_count == 3

    service.repository.session.commit.assert_called_once()


def test_request_exceeding_limit_is_rejected(service, flask_app):
    counter = make_counter(request_count=3)

    service.repository.get_counter_for_update.return_value = counter

    with flask_app.app_context():
        result = service.consume_request(1)

    assert result == {
        "allowed": False,
        "remaining": 0,
        "retry_after": 50,
    }

    assert counter.request_count == 3

    service.repository.session.commit.assert_not_called()
    service.repository.session.rollback.assert_called_once()


def test_expired_window_resets_counter(service, flask_app):
    counter = make_counter(
        request_count=3,
        seconds_ago=60,
    )

    service.repository.get_counter_for_update.return_value = counter

    with flask_app.app_context():
        result = service.consume_request(1)

    assert result["allowed"] is True
    assert result["remaining"] == 2

    assert counter.request_count == 1
    assert counter.window_start == NOW


def test_revoked_key_is_rejected(service, flask_app):
    service.repository.lock_api_key.return_value = SimpleNamespace(revoked_at=NOW)

    with flask_app.app_context():
        with pytest.raises(ValueError, match="revoked"):
            service.consume_request(1)

    service.repository.get_counter_for_update.assert_not_called()
    service.repository.session.rollback.assert_called_once()


def test_database_error_rolls_back_transaction(service, flask_app):
    service.repository.get_counter_for_update.side_effect = RuntimeError("Database error")

    with flask_app.app_context():
        with pytest.raises(RuntimeError, match="Database error"):
            service.consume_request(1)

    service.repository.session.rollback.assert_called_once()
