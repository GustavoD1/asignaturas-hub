from splent_framework.services.BaseService import BaseService

from app.features.api_keys.repositories import ApiKeyRepository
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
