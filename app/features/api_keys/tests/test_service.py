import pytest

from app import db
from app.features.api_keys.models import ApiKey
from app.features.api_keys.security import hash_api_key
from app.features.api_keys.services import ApiKeyService
from app.features.auth.repositories import UserRepository


pytestmark = [
    pytest.mark.service,
    pytest.mark.usefixtures("clean_database"),
]


def make_user(email):
    return UserRepository().create(
        email=email,
        password="testpass",
    )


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


def test_create_key_stores_hash_and_returns_plaintext(test_app):
    with test_app.app_context():
        user = make_user("service-create@example.com")
        service = ApiKeyService()

        created, plain_key = service.create_key(
            user_id=user.id,
            name="My application",
            scopes=["read:search", "read:datasets", "read:search"],
        )

        db.session.expire_all()
        stored = db.session.get(ApiKey, created.id)

        assert plain_key.startswith("ahk_")
        assert stored.key_hash == hash_api_key(plain_key)
        assert stored.key_hash != plain_key
        assert stored.user_id == user.id
        assert stored.name == "My application"
        assert stored.scopes == ["read:datasets", "read:search"]
        assert stored.revoked_at is None


def test_create_key_rejects_empty_name(test_app):
    with test_app.app_context():
        user = make_user("service-name@example.com")
        service = ApiKeyService()

        with pytest.raises(ValueError):
            service.create_key(
                user_id=user.id,
                name="   ",
                scopes=["read:datasets"],
            )

        assert db.session.query(ApiKey).count() == 0


def test_create_key_rejects_invalid_scopes(test_app):
    with test_app.app_context():
        user = make_user("service-scopes@example.com")
        service = ApiKeyService()

        with pytest.raises(ValueError):
            service.create_key(
                user_id=user.id,
                name="Invalid key",
                scopes=["write:datasets"],
            )

        assert db.session.query(ApiKey).count() == 0


def test_list_keys_returns_only_user_keys(test_app):
    with test_app.app_context():
        owner = make_user("service-owner@example.com")
        other = make_user("service-other@example.com")

        first = make_api_key(owner.id, "a" * 64)
        second = make_api_key(owner.id, "b" * 64)
        make_api_key(other.id, "c" * 64)

        result = ApiKeyService().list_keys(owner.id)

        assert {key.id for key in result} == {
            first.id,
            second.id,
        }


def test_revoke_key_updates_revocation_date(test_app):
    with test_app.app_context():
        owner = make_user("service-revoke@example.com")
        api_key = make_api_key(owner.id, "d" * 64)

        service = ApiKeyService()

        result = service.revoke_key(owner.id, api_key.id)

        db.session.expire_all()
        stored = db.session.get(ApiKey, api_key.id)

        assert result is True
        assert stored.revoked_at is not None

        first_revocation_date = stored.revoked_at

        assert service.revoke_key(owner.id, api_key.id) is True

        db.session.expire_all()
        stored = db.session.get(ApiKey, api_key.id)

        assert stored.revoked_at == first_revocation_date


def test_revoke_key_rejects_other_user(test_app):
    with test_app.app_context():
        owner = make_user("service-real-owner@example.com")
        other = make_user("service-foreign@example.com")

        api_key = make_api_key(owner.id, "e" * 64)

        result = ApiKeyService().revoke_key(other.id, api_key.id)

        db.session.expire_all()
        stored = db.session.get(ApiKey, api_key.id)

        assert result is False
        assert stored.revoked_at is None
