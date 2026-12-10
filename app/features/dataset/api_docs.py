"""Swagger documentation for the public dataset REST API."""

from flasgger import Swagger


def _error_response(description):
    return {
        "description": description,
        "schema": {"$ref": "#/definitions/Error"},
    }


def _secured_operation(summary, scope, response_schema):
    return {
        "tags": ["Datasets"],
        "summary": summary,
        "description": f"Requires a valid API key with the {scope} scope.",
        "security": [{"ApiKeyAuth": []}],
        "x-required-scope": scope,
        "produces": ["application/json"],
        "responses": {
            "200": {
                "description": "Successful response.",
                "schema": response_schema,
            },
            "401": _error_response("Missing, invalid or revoked API key."),
            "403": _error_response("Insufficient API key permissions."),
            "429": {
                **_error_response("API key rate limit exceeded."),
                "headers": {
                    "Retry-After": {
                        "description": "Seconds until another request is allowed.",
                        "type": "integer",
                    }
                },
            },
        },
    }


def _build_specification():
    dataset_schema = {"$ref": "#/definitions/Dataset"}
    collection_schema = {"$ref": "#/definitions/DatasetCollection"}

    list_datasets = _secured_operation(
        "List published datasets",
        "read:datasets",
        collection_schema,
    )

    get_dataset = _secured_operation(
        "Retrieve a published dataset",
        "read:datasets",
        dataset_schema,
    )

    get_dataset["parameters"] = [
        {
            "name": "id",
            "in": "path",
            "description": "Positive dataset identifier.",
            "required": True,
            "type": "integer",
            "minimum": 1,
        }
    ]

    get_dataset["responses"]["404"] = {
        "description": "Dataset not found or not published.",
        "schema": {"$ref": "#/definitions/NotFound"},
    }

    search_datasets = _secured_operation(
        "Search published datasets",
        "read:search",
        collection_schema,
    )

    search_datasets["parameters"] = [
        {
            "name": "q",
            "in": "query",
            "description": ("Search query. An empty query returns " "all eligible published results."),
            "required": False,
            "type": "string",
        }
    ]

    return {
        "swagger": "2.0",
        "info": {
            "title": "Asignaturas Hub REST API",
            "version": "1.0",
            "description": (
                "Read-only access to published datasets. "
                "API keys require the appropriate scope and "
                "are subject to per-key rate limiting."
            ),
        },
        "basePath": "/",
        "securityDefinitions": {
            "ApiKeyAuth": {
                "type": "apiKey",
                "name": "Authorization",
                "in": "header",
                "description": ("Enter Bearer followed by a space " "and your API key."),
            }
        },
        "paths": {
            "/api/v1/datasets/": {"get": list_datasets},
            "/api/v1/datasets/{id}": {"get": get_dataset},
            "/api/v1/search": {"get": search_datasets},
        },
        "definitions": {
            "Dataset": {
                "type": "object",
                "required": [
                    "dataset_id",
                    "created",
                    "name",
                    "doi",
                    "files",
                ],
                "properties": {
                    "dataset_id": {"type": "integer"},
                    "created": {
                        "type": "string",
                        "description": "Creation timestamp in ISO 8601 format.",
                    },
                    "name": {"type": "string"},
                    "doi": {"type": "string"},
                    "files": {
                        "type": "array",
                        "items": {"$ref": "#/definitions/DatasetFile"},
                    },
                },
            },
            "DatasetFile": {
                "type": "object",
                "required": ["file_id", "file_name", "size"],
                "properties": {
                    "file_id": {"type": "integer"},
                    "file_name": {"type": "string"},
                    "size": {
                        "type": "string",
                        "example": "2.0 KB",
                    },
                },
            },
            "DatasetCollection": {
                "type": "object",
                "required": ["items"],
                "properties": {
                    "items": {
                        "type": "array",
                        "items": dataset_schema,
                    }
                },
            },
            "Error": {
                "type": "object",
                "required": ["error"],
                "properties": {
                    "error": {"type": "string"},
                },
            },
            "NotFound": {
                "type": "object",
                "required": ["message"],
                "properties": {
                    "message": {"type": "string"},
                },
            },
        },
    }


def init_api_docs(app):
    """Register the public API specification and Swagger UI."""

    config = {
        "headers": [],
        "specs": [
            {
                "endpoint": "apispec_1",
                "route": "/apispec_1.json",
                "rule_filter": lambda rule: rule.rule.startswith("/api/v1/"),
                "model_filter": lambda tag: True,
            }
        ],
        "static_url_path": "/flasgger_static",
        "swagger_ui": True,
        "specs_route": "/apidocs/",
        "uiversion": 3,
    }

    Swagger(
        app,
        config=config,
        template=_build_specification(),
    )
