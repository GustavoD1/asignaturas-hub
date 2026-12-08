from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app import db
from app.features.auth.models import User, UserSession
from app.features.auth.services import extract_client_ip, parse_user_agent

pytestmark = pytest.mark.unit


def _create_user(email="session_model@example.com"):
    user = User.query.filter_by(email=email).first()
    if user:
        return user
    user = User(email=email)
    user.set_password("StrongPass123!")
    db.session.add(user)
    db.session.commit()
    return user


def test_user_session_creation_defaults(test_client):
    with test_client.application.app_context():
        user = _create_user()
        user_session = UserSession(
            user_id=user.id,
            session_token="tok_unique_123456",
            device_info="Chrome on Linux",
            ip_address="203.0.113.10",
        )
        db.session.add(user_session)
        db.session.commit()

        assert user_session.id is not None
        assert user_session.created_at is not None
        assert user_session.last_active_at is not None
        assert user_session.user_id == user.id


def test_user_session_token_must_be_unique(test_client):
    with test_client.application.app_context():
        user = _create_user("unique_tok@example.com")
        first = UserSession(
            user_id=user.id,
            session_token="duplicate_token",
            device_info="Firefox on Linux",
            ip_address="198.51.100.1",
        )
        second = UserSession(
            user_id=user.id,
            session_token="duplicate_token",
            device_info="Chrome on Windows",
            ip_address="198.51.100.2",
        )
        db.session.add(first)
        db.session.commit()

        db.session.add(second)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_user_get_id_embeds_session_token(test_client):
    with test_client.application.app_context():
        user = _create_user("get_id@example.com")
        assert user.get_id() == str(user.id)

        user.session_token = "abc987token"
        assert user.get_id() == f"{user.id}:abc987token"


@pytest.mark.parametrize(
    ("ua_string", "expected_fragments"),
    [
        (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            ["Chrome", "Linux"],
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
            ["Safari", "iPhone"],
        ),
        ("", ["Unknown"]),
        (None, ["Unknown"]),
    ],
)
def test_parse_user_agent(ua_string, expected_fragments):
    parsed = parse_user_agent(ua_string)
    for fragment in expected_fragments:
        assert fragment.lower() in parsed.lower()


def test_extract_client_ip_prefers_nginx_forwarded_for():
    req_with_proxy = SimpleNamespace(
        headers={"X-Forwarded-For": "203.0.113.42, 10.0.0.2"},
        remote_addr="127.0.0.1",
    )
    req_with_real_ip = SimpleNamespace(
        headers={"X-Real-IP": "198.51.100.77"},
        remote_addr="127.0.0.1",
    )
    req_direct = SimpleNamespace(
        headers={},
        remote_addr="192.0.2.15",
    )

    assert extract_client_ip(req_with_proxy) == "203.0.113.42"
    assert extract_client_ip(req_with_real_ip) == "198.51.100.77"
    assert extract_client_ip(req_direct) == "192.0.2.15"
