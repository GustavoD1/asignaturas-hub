"""Unit tests for the asignatura feature.

Pure logic only — no Flask app, no database. Anything that needs persistence
or the test client belongs in test_service.py or test_integration.py.
"""

import pytest

pytestmark = pytest.mark.unit


def test_asignatura_placeholder():
    assert True
