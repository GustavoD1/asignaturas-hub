import pytest

from app.features.api_keys.security import (
    generate_api_key,
    hash_api_key,
    validate_scopes,
)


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

    expected_hash = (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )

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
