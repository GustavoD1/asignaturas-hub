"""HTTP integration tests for the asignatura feature.

Drive the application through the Flask test client. The ``test_client``
fixture from splent_framework rebuilds a clean DB per test for full isolation.
"""
import pytest


pytestmark = pytest.mark.integration


def test_asignatura_index_redirects_anonymous_users_to_login(test_client):
    response = test_client.get("/asignatura", follow_redirects=False)

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_asignatura_index_responds_for_authenticated_users(test_client):
    signup_response = test_client.post(
        "/signup/",
        data={
            "email": "asignatura-owner@example.com",
            "password": "ownerpass",
            "name": "Laura",
            "surname": "Test",
        },
        follow_redirects=False,
    )
    assert signup_response.status_code in (302, 303)

    response = test_client.get("/asignatura", follow_redirects=False)

    assert response.status_code == 200
