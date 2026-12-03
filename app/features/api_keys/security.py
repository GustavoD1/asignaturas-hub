import hashlib
import secrets


ALLOWED_SCOPES = frozenset({"read:datasets", "read:search"})


def generate_api_key() -> str:
    """Generate a cryptographically secure API key."""
    return "ahk_" + secrets.token_urlsafe(32)


def hash_api_key(api_key: str) -> str:
    """Calculate the SHA-256 hash of an API key."""
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def validate_scopes(scopes: list[str]) -> list[str]:
    """Validate and normalize the requested API key scopes."""
    if not isinstance(scopes, list) or not scopes:
        raise ValueError("At least one scope is required.")

    if any(not isinstance(scope, str) or scope not in ALLOWED_SCOPES for scope in scopes):
        raise ValueError("Invalid API key scope.")

    return sorted(set(scopes))
