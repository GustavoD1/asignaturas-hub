import pytest

from app import db
from app.features.api_keys.models import ApiKey
from app.features.api_keys.security import hash_api_key
from app.features.auth.repositories import UserRepository
from app.features.auth.services import UserSessionService

pytestmark = pytest.mark.integration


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


def login_as(client, user):
    user_session = UserSessionService().create_session(
        user_id=user.id,
        user_agent="pytest-client",
        ip_address="127.0.0.1",
    )
    user.session_token = user_session.session_token
    with client.session_transaction() as session:
        session["_user_id"] = user.get_id()
        session["_fresh"] = True


def csrf_headers(client):
    response = client.get("/profile/api-keys")
    assert response.status_code == 200

    return {"X-CSRFToken": response.get_json()["csrf_token"]}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/profile/api-keys"),
        ("post", "/profile/api-keys"),
        ("post", "/profile/api-keys/1/revoke"),
    ],
)
def test_unauthenticated_user_cannot_manage_keys(test_app, test_client, method, path):
    response = getattr(test_client, method)(path)

    assert response.status_code == 401


def test_create_key_requires_csrf(test_app, test_client):
    with test_app.app_context():
        user = make_user("csrf@example.com")
        login_as(test_client, user)

        response = test_client.post(
            "/profile/api-keys",
            json={
                "name": "My key",
                "scopes": ["read:datasets"],
            },
        )

        assert response.status_code == 400
        assert db.session.query(ApiKey).count() == 0


def test_create_key_returns_plaintext_and_stores_hash(test_app, test_client):
    with test_app.app_context():
        user = make_user("create@example.com")
        login_as(test_client, user)

        response = test_client.post(
            "/profile/api-keys",
            json={
                "name": "My application",
                "scopes": ["read:datasets"],
            },
            headers=csrf_headers(test_client),
        )

        assert response.status_code == 201
        assert response.headers["Cache-Control"] == "no-store"

        data = response.get_json()
        plain_key = data["key"]

        db.session.expire_all()
        stored = db.session.get(ApiKey, data["api_key"]["id"])

        assert plain_key.startswith("ahk_")
        assert stored.user_id == user.id
        assert stored.key_hash == hash_api_key(plain_key)
        assert stored.key_hash != plain_key

        # The plaintext key and its hash must not appear in listings.
        listing = test_client.get("/profile/api-keys").get_json()

        assert "key" not in listing["api_keys"][0]
        assert "key_hash" not in listing["api_keys"][0]


def test_create_key_rejects_invalid_scopes(test_app, test_client):
    with test_app.app_context():
        user = make_user("invalid@example.com")
        login_as(test_client, user)

        response = test_client.post(
            "/profile/api-keys",
            json={
                "name": "Invalid key",
                "scopes": ["write:datasets"],
            },
            headers=csrf_headers(test_client),
        )

        assert response.status_code == 400
        assert db.session.query(ApiKey).count() == 0


def test_list_keys_returns_only_own_keys(test_app, test_client):
    with test_app.app_context():
        owner = make_user("owner@example.com")
        other = make_user("other@example.com")

        own_key = make_api_key(owner.id, "a" * 64)
        make_api_key(other.id, "b" * 64)

        login_as(test_client, owner)

        response = test_client.get("/profile/api-keys")

        assert response.status_code == 200

        keys = response.get_json()["api_keys"]

        assert len(keys) == 1
        assert keys[0]["id"] == own_key.id
        assert "key_hash" not in keys[0]


def test_revoke_key_updates_revocation_date(test_app, test_client):
    with test_app.app_context():
        owner = make_user("revoke@example.com")
        api_key = make_api_key(owner.id, "c" * 64)

        login_as(test_client, owner)
        headers = csrf_headers(test_client)

        response = test_client.post(
            f"/profile/api-keys/{api_key.id}/revoke",
            headers=headers,
        )

        assert response.status_code == 200

        db.session.expire_all()
        stored = db.session.get(ApiKey, api_key.id)

        assert stored.revoked_at is not None
        original_date = stored.revoked_at

        # Revoking the same key again must preserve its original date.
        response = test_client.post(
            f"/profile/api-keys/{api_key.id}/revoke",
            headers=headers,
        )

        assert response.status_code == 200

        db.session.expire_all()
        stored = db.session.get(ApiKey, api_key.id)

        assert stored.revoked_at == original_date


def test_user_cannot_revoke_another_users_key(test_app, test_client):
    with test_app.app_context():
        owner = make_user("real-owner@example.com")
        other = make_user("other-user@example.com")

        api_key = make_api_key(owner.id, "d" * 64)

        login_as(test_client, other)

        response = test_client.post(
            f"/profile/api-keys/{api_key.id}/revoke",
            headers=csrf_headers(test_client),
        )

        assert response.status_code == 404

        db.session.expire_all()
        stored = db.session.get(ApiKey, api_key.id)

        assert stored.revoked_at is None


def test_revoke_key_requires_csrf(test_app, test_client):
    with test_app.app_context():
        owner = make_user("revoke-csrf@example.com")
        api_key = make_api_key(owner.id, "e" * 64)

        login_as(test_client, owner)

        response = test_client.post(
            f"/profile/api-keys/{api_key.id}/revoke",
        )

        assert response.status_code == 400

        db.session.expire_all()
        stored = db.session.get(ApiKey, api_key.id)

        assert stored.revoked_at is None
