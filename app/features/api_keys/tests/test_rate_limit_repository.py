import pytest

from app import db
from app.features.api_keys.repositories import (
    ApiKeyRateLimitRepository,
    ApiKeyRepository,
)
from app.features.auth.models import utc_now_naive
from app.features.auth.repositories import UserRepository

pytestmark = [
    pytest.mark.repository,
    pytest.mark.usefixtures("clean_database"),
]


def create_test_key(email, key_hash):
    user = UserRepository().create(
        email=email,
        password="testpass",
    )

    return ApiKeyRepository().create(
        user_id=user.id,
        name="Rate limit test key",
        key_hash=key_hash,
        scopes=["read:datasets"],
    )


def test_create_and_retrieve_rate_limit_counter(test_app):
    with test_app.app_context():
        api_key = create_test_key(
            "rate-limit-create@example.com",
            "a" * 64,
        )

        repository = ApiKeyRateLimitRepository()

        assert repository.lock_api_key(api_key.id) is not None
        assert repository.get_counter_for_update(api_key.id) is None

        now = utc_now_naive().replace(microsecond=0)

        repository.create_counter(
            api_key_id=api_key.id,
            window_start=now,
        )

        db.session.commit()
        db.session.expire_all()

        stored = repository.get_counter_for_update(api_key.id)

        assert stored is not None
        assert stored.api_key_id == api_key.id
        assert stored.request_count == 0
        assert stored.window_start == now


def test_different_api_keys_have_independent_counters(test_app):
    with test_app.app_context():
        first_key = create_test_key(
            "rate-limit-first@example.com",
            "b" * 64,
        )

        second_key = create_test_key(
            "rate-limit-second@example.com",
            "c" * 64,
        )

        repository = ApiKeyRateLimitRepository()
        now = utc_now_naive()

        first_counter = repository.create_counter(first_key.id, now)
        second_counter = repository.create_counter(second_key.id, now)

        first_counter.request_count = 5
        second_counter.request_count = 2

        db.session.commit()
        db.session.expire_all()

        stored_first = repository.get_counter_for_update(first_key.id)
        stored_second = repository.get_counter_for_update(second_key.id)

        assert stored_first.request_count == 5
        assert stored_second.request_count == 2
