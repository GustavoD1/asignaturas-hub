"""Integration tests for API key rate limiting."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from flask import jsonify

from app import db
from app.features.api_keys.decorators import require_api_key
from app.features.api_keys.models import ApiKeyRateLimit
from app.features.api_keys.services import ApiKeyRateLimitService, ApiKeyService
from app.features.auth.models import User, utc_now_naive
from app.features.auth.repositories import UserRepository

pytestmark = [
    pytest.mark.integration,
    pytest.mark.usefixtures("clean_database"),
]


@pytest.fixture
def configured_app(test_app, monkeypatch):
    """Configure a small rate limit for integration tests."""
    monkeypatch.setitem(
        test_app.config,
        "API_KEY_RATE_LIMIT_MAX_REQUESTS",
        3,
    )
    monkeypatch.setitem(
        test_app.config,
        "API_KEY_RATE_LIMIT_WINDOW_SECONDS",
        60,
    )
    return test_app


def create_test_user(email):
    return UserRepository().create(
        email=email,
        password="testpass",
    )


def create_test_key(user_id):
    api_key, _ = ApiKeyService().create_key(
        user_id=user_id,
        name="Rate limit integration key",
        scopes=["read:datasets"],
    )
    return api_key


def test_first_request_is_persisted(configured_app):
    with configured_app.app_context():
        user = create_test_user("rate-first@example.com")
        api_key = create_test_key(user.id)

        result = ApiKeyRateLimitService().consume_request(api_key.id)

        assert result == {
            "allowed": True,
            "remaining": 2,
            "retry_after": 0,
        }

        db.session.rollback()

        counter = db.session.get(ApiKeyRateLimit, api_key.id)

        assert counter is not None
        assert counter.request_count == 1


def test_request_exceeding_limit_is_rejected(configured_app):
    with configured_app.app_context():
        user = create_test_user("rate-limit@example.com")
        api_key = create_test_key(user.id)

        service = ApiKeyRateLimitService()

        for remaining in (2, 1, 0):
            result = service.consume_request(api_key.id)

            assert result["allowed"] is True
            assert result["remaining"] == remaining

        blocked = service.consume_request(api_key.id)

        assert blocked["allowed"] is False
        assert blocked["remaining"] == 0
        assert 1 <= blocked["retry_after"] <= 60

        db.session.rollback()

        counter = db.session.get(ApiKeyRateLimit, api_key.id)

        assert counter.request_count == 3


def test_different_keys_have_independent_limits(configured_app):
    with configured_app.app_context():
        user = create_test_user("rate-independent@example.com")

        first_key = create_test_key(user.id)
        second_key = create_test_key(user.id)

        service = ApiKeyRateLimitService()

        for _ in range(3):
            service.consume_request(first_key.id)

        first_result = service.consume_request(first_key.id)
        second_result = service.consume_request(second_key.id)

        assert first_result["allowed"] is False
        assert second_result["allowed"] is True
        assert second_result["remaining"] == 2

        db.session.rollback()

        first_counter = db.session.get(ApiKeyRateLimit, first_key.id)
        second_counter = db.session.get(ApiKeyRateLimit, second_key.id)

        assert first_counter.request_count == 3
        assert second_counter.request_count == 1


def test_expired_window_resets_counter(configured_app):
    with configured_app.app_context():
        user = create_test_user("rate-expired@example.com")
        api_key = create_test_key(user.id)

        service = ApiKeyRateLimitService()

        for _ in range(3):
            service.consume_request(api_key.id)

        db.session.rollback()
        counter = db.session.get(ApiKeyRateLimit, api_key.id)

        old_window_start = utc_now_naive().replace(microsecond=0) - timedelta(seconds=61)

        counter.window_start = old_window_start
        db.session.commit()

        result = service.consume_request(api_key.id)

        assert result["allowed"] is True
        assert result["remaining"] == 2

        db.session.rollback()

        updated = db.session.get(ApiKeyRateLimit, api_key.id)

        assert updated.request_count == 1
        assert updated.window_start > old_window_start


def test_revoked_key_cannot_consume_requests(configured_app):
    with configured_app.app_context():
        user = create_test_user("rate-revoked@example.com")
        api_key = create_test_key(user.id)

        assert ApiKeyService().revoke_key(user.id, api_key.id)

        with pytest.raises(ValueError, match="revoked"):
            ApiKeyRateLimitService().consume_request(api_key.id)

        counter = db.session.get(ApiKeyRateLimit, api_key.id)

        assert counter is None


def test_concurrent_requests_respect_rate_limit(configured_app):
    """Concurrent requests must not exceed the per-key quota."""
    total_requests = 6

    with configured_app.app_context():
        user = create_test_user("rate-concurrent@example.com")
        api_key = create_test_key(user.id)
        api_key_id = api_key.id

    barrier = Barrier(total_requests)

    def consume_request(_):
        with configured_app.app_context():
            barrier.wait(timeout=20)

            service = ApiKeyRateLimitService()
            return service.consume_request(api_key_id)

    with ThreadPoolExecutor(max_workers=total_requests) as executor:
        results = list(
            executor.map(
                consume_request,
                range(total_requests),
            )
        )

    allowed_requests = sum(result["allowed"] for result in results)

    rejected_requests = sum(not result["allowed"] for result in results)

    assert allowed_requests == 3
    assert rejected_requests == 3

    with configured_app.app_context():
        db.session.expire_all()

        counter = db.session.get(ApiKeyRateLimit, api_key_id)

        assert counter is not None
        assert counter.request_count == 3


def test_rate_limit_does_not_commit_unrelated_changes(configured_app):
    """The rate limiter must not commit unrelated pending changes."""
    with configured_app.app_context():
        user = create_test_user("rate-transaction@example.com")
        api_key = create_test_key(user.id)

        user_id = user.id
        api_key_id = api_key.id

        # Modify a user without committing the change.
        user.email = "uncommitted-change@example.com"

        # Consume a request using the rate limiter.
        result = ApiKeyRateLimitService().consume_request(api_key_id)

        assert result["allowed"] is True

        # Undo the changes that were never explicitly committed.
        db.session.rollback()
        db.session.expire_all()

        stored_user = db.session.get(User, user_id)

        # The rate limiter must not have committed this change.
        assert stored_user.email == "rate-transaction@example.com"


def test_http_rate_limit_returns_429_with_retry_after(configured_app):
    """A real API key must be blocked after exhausting its HTTP quota."""
    with configured_app.app_context():
        user = create_test_user("rate-http@example.com")

        api_key, plain_key = ApiKeyService().create_key(
            user_id=user.id,
            name="HTTP rate limit test",
            scopes=["read:datasets"],
        )

        api_key_id = api_key.id

        @require_api_key("read:datasets")
        def protected_endpoint():
            return jsonify({"message": "Access granted"})

        def make_request():
            with configured_app.test_request_context(
                "/test/protected",
                headers={
                    "Authorization": f"Bearer {plain_key}",
                },
            ):
                return configured_app.make_response(protected_endpoint())

        # The first three requests must be accepted.
        for _ in range(3):
            response = make_request()

            assert response.status_code == 200

        # The fourth request must be rejected.
        blocked = make_request()

        assert blocked.status_code == 429
        assert blocked.get_json() == {"error": "API key rate limit exceeded."}

        assert 1 <= int(blocked.headers["Retry-After"]) <= 60

        # Verify that rejected requests do not increase the counter.
        db.session.rollback()

        counter = db.session.get(ApiKeyRateLimit, api_key_id)

        assert counter.request_count == 3
