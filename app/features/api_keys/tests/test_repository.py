import pytest

from app import db
from app.features.api_keys.models import ApiKey
from app.features.api_keys.repositories import ApiKeyRepository
from app.features.auth.models import utc_now_naive
from app.features.auth.repositories import UserRepository


pytestmark = [
    pytest.mark.repository,
    pytest.mark.usefixtures("clean_database"),
]


def make_user(email):
    return UserRepository().create(email=email, password="testpass")


def make_api_key(user_id, key_hash):
    api_key = ApiKey(
        user_id=user_id,
        name="Test key",
        key_hash=key_hash,
        scopes=["read:datasets"],
    )

    db.session.add(api_key)
    db.session.commit()

    return api_key


def test_create_persists_api_key(test_app):
    with test_app.app_context():
        user = make_user("api-create@example.com")
        repo = ApiKeyRepository()

        created = repo.create(
            user_id=user.id,
            name="My API key",
            key_hash="a" * 64,
            scopes=["read:datasets"],
        )

        db.session.expire_all()
        stored = db.session.get(ApiKey, created.id)

        assert stored is not None
        assert stored.user_id == user.id
        assert stored.name == "My API key"
        assert stored.key_hash == "a" * 64
        assert stored.scopes == ["read:datasets"]
        assert stored.revoked_at is None


def test_get_by_hash_returns_matching_key(test_app):
    with test_app.app_context():
        user = make_user("api-hash@example.com")
        api_key = make_api_key(user.id, "b" * 64)
        repo = ApiKeyRepository()

        found = repo.get_by_hash("b" * 64)

        assert found is not None
        assert found.id == api_key.id
        assert repo.get_by_hash("c" * 64) is None


def test_get_by_user_returns_only_own_keys(test_app):
    with test_app.app_context():
        owner = make_user("api-owner@example.com")
        other = make_user("api-other@example.com")

        first_key = make_api_key(owner.id, "d" * 64)
        second_key = make_api_key(owner.id, "e" * 64)
        make_api_key(other.id, "f" * 64)

        found = ApiKeyRepository().get_by_user(owner.id)

        assert {key.id for key in found} == {
            first_key.id,
            second_key.id,
        }


def test_get_by_id_and_user_checks_ownership(test_app):
    with test_app.app_context():
        owner = make_user("api-key-owner@example.com")
        other = make_user("api-key-other@example.com")
        api_key = make_api_key(owner.id, "1" * 64)

        repo = ApiKeyRepository()

        assert repo.get_by_id_and_user(api_key.id, owner.id) is not None
        assert repo.get_by_id_and_user(api_key.id, other.id) is None


def test_save_persists_revocation(test_app):
    with test_app.app_context():
        user = make_user("api-revoke@example.com")
        api_key = make_api_key(user.id, "2" * 64)

        api_key.revoked_at = utc_now_naive()
        ApiKeyRepository().save(api_key)

        db.session.expire_all()
        stored = db.session.get(ApiKey, api_key.id)

        assert stored.revoked_at is not None
