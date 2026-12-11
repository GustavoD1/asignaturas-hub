from splent_framework.repositories.BaseRepository import BaseRepository

from app.features.api_keys.models import ApiKey, ApiKeyRateLimit


class ApiKeyRepository(BaseRepository):
    def __init__(self):
        super().__init__(ApiKey)

    def create(self, user_id, name, key_hash, scopes):
        api_key = ApiKey(
            user_id=user_id,
            name=name,
            key_hash=key_hash,
            scopes=scopes,
        )

        self.session.add(api_key)
        self.session.commit()

        return api_key

    def get_by_hash(self, key_hash):
        return ApiKey.query.filter_by(key_hash=key_hash).first()

    def get_by_user(self, user_id):
        return ApiKey.query.filter_by(user_id=user_id).all()

    def get_by_id_and_user(self, key_id, user_id):
        return ApiKey.query.filter_by(
            id=key_id,
            user_id=user_id,
        ).first()

    def save(self, api_key):
        self.session.add(api_key)
        self.session.commit()

        return api_key


class ApiKeyRateLimitRepository(BaseRepository):
    def __init__(self, session=None):
        super().__init__(ApiKeyRateLimit)

        if session is not None:
            self.session = session

    def lock_api_key(self, api_key_id):
        """Lock and refresh the API key row during rate limit updates."""
        return self.session.query(ApiKey).filter_by(id=api_key_id).populate_existing().with_for_update().first()

    def get_counter_for_update(self, api_key_id):
        """Retrieve the counter using a locking read."""
        return self.session.query(ApiKeyRateLimit).filter_by(api_key_id=api_key_id).with_for_update().first()

    def create_counter(self, api_key_id, window_start):
        """Create a counter without committing the transaction."""
        counter = ApiKeyRateLimit(
            api_key_id=api_key_id,
            request_count=0,
            window_start=window_start,
        )

        self.session.add(counter)
        self.session.flush()

        return counter
