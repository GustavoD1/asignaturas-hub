"""Integration tests for the public API documentation."""

import pytest

pytestmark = pytest.mark.integration

SPEC_URL = "/apispec_1.json"

EXPECTED_ENDPOINTS = {
    "/api/v1/datasets/": "read:datasets",
    "/api/v1/datasets/{id}": "read:datasets",
    "/api/v1/search": "read:search",
}


@pytest.fixture
def specification(test_app):
    response = test_app.test_client().get(SPEC_URL)

    assert response.status_code == 200

    return response.get_json()


def test_swagger_ui_is_publicly_accessible(test_app):
    response = test_app.test_client().get("/apidocs/")

    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert b"swagger" in response.data.lower()


def test_openapi_specification_is_public(specification):
    assert specification["swagger"] == "2.0"
    assert specification["info"]["title"] == "Asignaturas Hub REST API"


def test_specification_documents_api_key_authentication(specification):
    security = specification["securityDefinitions"]["ApiKeyAuth"]

    assert security["type"] == "apiKey"
    assert security["in"] == "header"
    assert security["name"] == "Authorization"
    assert "Bearer" in security["description"]


def test_specification_documents_expected_endpoints(specification):
    assert set(specification["paths"]) == set(EXPECTED_ENDPOINTS)

    for path in EXPECTED_ENDPOINTS:
        assert set(specification["paths"][path]) == {"get"}


@pytest.mark.parametrize(
    "path,scope",
    EXPECTED_ENDPOINTS.items(),
)
def test_specification_documents_required_scope(
    specification,
    path,
    scope,
):
    operation = specification["paths"][path]["get"]

    assert operation["security"] == [{"ApiKeyAuth": []}]
    assert operation["x-required-scope"] == scope
    assert scope in operation["description"]


@pytest.mark.parametrize("path", EXPECTED_ENDPOINTS)
def test_specification_documents_security_errors(
    specification,
    path,
):
    responses = specification["paths"][path]["get"]["responses"]

    assert {"200", "401", "403", "429"} <= set(responses)
    assert "Retry-After" in responses["429"]["headers"]


def test_specification_documents_dataset_identifier(specification):
    operation = specification["paths"]["/api/v1/datasets/{id}"]["get"]

    assert operation["parameters"] == [
        {
            "name": "id",
            "in": "path",
            "description": "Positive dataset identifier.",
            "required": True,
            "type": "integer",
            "minimum": 1,
        }
    ]

    assert "404" in operation["responses"]


def test_specification_documents_search_query(specification):
    operation = specification["paths"]["/api/v1/search"]["get"]
    parameter = operation["parameters"][0]

    assert parameter["name"] == "q"
    assert parameter["in"] == "query"
    assert parameter["type"] == "string"
    assert parameter["required"] is False


def test_specification_documents_response_schemas(specification):
    definitions = specification["definitions"]

    assert {
        "Dataset",
        "DatasetFile",
        "DatasetCollection",
        "Error",
        "NotFound",
    } <= set(definitions)

    assert set(definitions["Dataset"]["properties"]) == {
        "dataset_id",
        "created",
        "name",
        "doi",
        "files",
    }

    assert set(definitions["DatasetFile"]["properties"]) == {
        "file_id",
        "file_name",
        "size",
    }


@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/v1/datasets/",
        "/api/v1/datasets/1",
        "/api/v1/search",
    ],
)
def test_swagger_does_not_bypass_api_authentication(
    test_app,
    endpoint,
):
    response = test_app.test_client().get(endpoint)

    assert response.status_code == 401
