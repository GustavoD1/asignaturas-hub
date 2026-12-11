import pytest

from app import create_app

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("endpoint", [None, "http://127.0.0.1:1"], ids=["disabled", "unreachable"])
def test_create_app_starts_with_optional_elasticsearch(monkeypatch, endpoint):
    monkeypatch.setenv("SECRET_KEY", "boot-regression-test")
    if endpoint is None:
        monkeypatch.delenv("ELASTICSEARCH_URL", raising=False)
    else:
        monkeypatch.setenv("ELASTICSEARCH_URL", endpoint)

    app = create_app("production")

    assert app.config["ELASTICSEARCH_URL"] == endpoint
    assert app.url_map.bind("localhost").match("/explore", method="POST")[0] == "explore.search"
