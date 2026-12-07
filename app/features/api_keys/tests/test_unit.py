from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.features.api_keys.security import (
    generate_api_key,
    hash_api_key,
    validate_scopes,
)
from app.features.api_keys.services import ApiKeyService


@pytest.mark.unit
def test_generate_api_key_creates_unique_keys():
    first_key = generate_api_key()
    second_key = generate_api_key()

    assert first_key.startswith("ahk_")
    assert second_key.startswith("ahk_")
    assert first_key != second_key


@pytest.mark.unit
def test_hash_api_key_returns_expected_sha256():
    api_key = "abc"

    expected_hash = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"

    result = hash_api_key(api_key)

    assert result == expected_hash


@pytest.mark.unit
def test_validate_scopes_accepts_valid_scopes_without_duplicates():
    scopes = ["read:search", "read:datasets", "read:search"]

    result = validate_scopes(scopes)

    assert result == ["read:datasets", "read:search"]


@pytest.mark.unit
def test_validate_scopes_rejects_invalid_scopes():
    with pytest.raises(ValueError):
        validate_scopes(["write:datasets"])


def make_authentication_service():
    """Create a service with a mocked repository."""
    service = ApiKeyService.__new__(ApiKeyService)
    service.repository = Mock()
    return service


def test_authenticate_valid_api_key():
    service = make_authentication_service()

    api_key = SimpleNamespace(revoked_at=None)
    service.repository.get_by_hash.return_value = api_key

    result = service.authenticate_key("ahk_example_key")

    assert result is api_key

    service.repository.get_by_hash.assert_called_once_with(hash_api_key("ahk_example_key"))


def test_authenticate_nonexistent_api_key():
    service = make_authentication_service()

    service.repository.get_by_hash.return_value = None

    result = service.authenticate_key("ahk_nonexistent_key")

    assert result is None


def test_authenticate_revoked_api_key():
    service = make_authentication_service()

    api_key = SimpleNamespace(revoked_at="2026-12-06")
    service.repository.get_by_hash.return_value = api_key

    result = service.authenticate_key("ahk_revoked_key")

    assert result is None


@pytest.mark.parametrize("invalid_key", [None, "", 123])
def test_authenticate_rejects_invalid_input(invalid_key):
    service = make_authentication_service()

    result = service.authenticate_key(invalid_key)

    assert result is None
    service.repository.get_by_hash.assert_not_called()
