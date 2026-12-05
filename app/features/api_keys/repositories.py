from splent_framework.repositories.BaseRepository import BaseRepository

from app.features.api_keys.models import ApiKey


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
