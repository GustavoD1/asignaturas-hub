from datetime import datetime, timedelta

import pytest

from app.features.auth.models import UserSession
from app.features.profile import services as profile_services

pytestmark = pytest.mark.unit


def _make_session(
    session_id: int,
    token: str,
    device: str,
    ip: str,
    created_at: datetime,
    last_active: datetime,
) -> UserSession:
    return UserSession(
        id=session_id,
        session_token=token,
        device_info=device,
        ip_address=ip,
        created_at=created_at,
        last_active_at=last_active,
    )


def test_build_session_view_items_marks_only_matching_token_as_current():
    now = datetime(2026, 12, 9, 18, 0, 0)
    sessions = [
        _make_session(1, "tok_current", "Firefox on Linux", "203.0.113.10", now - timedelta(hours=2), now),
        _make_session(2, "tok_mobile", "Safari on iPhone", "198.51.100.20", now - timedelta(days=1), now),
    ]

    items = profile_services.build_session_view_items(sessions, current_session_token="tok_current")

    assert len(items) == 2
    assert items[0]["id"] == 1
    assert items[0]["device_info"] == "Firefox on Linux"
    assert items[0]["ip_address"] == "203.0.113.10"
    assert items[0]["is_current"] is True

    assert items[1]["id"] == 2
    assert items[1]["device_info"] == "Safari on iPhone"
    assert items[1]["ip_address"] == "198.51.100.20"
    assert items[1]["is_current"] is False


def test_build_session_view_items_handles_missing_current_token():
    now = datetime(2026, 12, 9, 18, 0, 0)
    sessions = [
        _make_session(1, "tok_a", "Chrome on Windows", "203.0.113.11", now, now),
    ]

    items = profile_services.build_session_view_items(sessions, current_session_token=None)

    assert len(items) == 1
    assert items[0]["is_current"] is False
