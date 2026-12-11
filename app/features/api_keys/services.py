import math
from datetime import timedelta

from flask import current_app
from splent_framework.services.BaseService import BaseService
from sqlalchemy.orm import Session

from app import db
from app.features.api_keys.repositories import ApiKeyRateLimitRepository, ApiKeyRepository
from app.features.api_keys.security import (
    generate_api_key,
    hash_api_key,
    validate_scopes,
)
from app.features.auth.models import utc_now_naive


class ApiKeyService(BaseService):
    def __init__(self):
        super().__init__(ApiKeyRepository())

    def create_key(self, user_id, name, scopes):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("API key name is required.")

        name = name.strip()

        if len(name) > 100:
            raise ValueError("API key name is too long.")

        validated_scopes = validate_scopes(scopes)

        plain_key = generate_api_key()

        api_key = self.repository.create(
            user_id=user_id,
            name=name,
            key_hash=hash_api_key(plain_key),
            scopes=validated_scopes,
        )

        return api_key, plain_key

    def list_keys(self, user_id):
        return self.repository.get_by_user(user_id)

    def revoke_key(self, user_id, key_id):
        api_key = self.repository.get_by_id_and_user(key_id, user_id)

        if api_key is None:
            return False

        if api_key.revoked_at is None:
            api_key.revoked_at = utc_now_naive()
            self.repository.save(api_key)

        return True

    def authenticate_key(self, plain_key):
        """Return the active API key or None if authentication fails."""
        if not isinstance(plain_key, str) or not plain_key:
            return None

        key_hash = hash_api_key(plain_key)
        api_key = self.repository.get_by_hash(key_hash)

        if api_key is None or api_key.revoked_at is not None:
            return None

        return api_key


class ApiKeyInactiveError(ValueError):
    """Raised when an API key no longer exists or has been revoked."""


class ApiKeyRateLimitService:
    """Enforce an independent request limit for each API key."""

    def __init__(self):
        independent_session = Session(db.engine)

        self.repository = ApiKeyRateLimitRepository(session=independent_session)

    @property
    def max_requests(self):
        return int(current_app.config.get("API_KEY_RATE_LIMIT_MAX_REQUESTS", 60))

    @property
    def window_seconds(self):
        return int(current_app.config.get("API_KEY_RATE_LIMIT_WINDOW_SECONDS", 60))

    def consume_request(self, api_key_id):
        """Consume one request if the API key has remaining quota."""
        try:
            api_key = self.repository.lock_api_key(api_key_id)

            if api_key is None or api_key.revoked_at is not None:
                raise ApiKeyInactiveError("API key not found or revoked.")

            now = utc_now_naive().replace(microsecond=0)

            counter = self.repository.get_counter_for_update(api_key_id)

            if counter is None:
                counter = self.repository.create_counter(api_key_id, now)

            elif (now - counter.window_start).total_seconds() >= self.window_seconds:
                counter.request_count = 0
                counter.window_start = now

            if counter.request_count >= self.max_requests:
                window_end = counter.window_start + timedelta(seconds=self.window_seconds)

                retry_after = max(
                    1,
                    math.ceil((window_end - now).total_seconds()),
                )

                self.repository.session.rollback()

                return {
                    "allowed": False,
                    "remaining": 0,
                    "retry_after": retry_after,
                }

            counter.request_count += 1

            remaining = self.max_requests - counter.request_count

            self.repository.session.commit()

            return {
                "allowed": True,
                "remaining": remaining,
                "retry_after": 0,
            }

        except Exception:
            self.repository.session.rollback()
            raise
        finally:
            self.repository.session.close()
