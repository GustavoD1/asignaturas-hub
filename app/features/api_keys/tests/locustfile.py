"""Load tests for API key authentication and rate limiting."""

import os

from locust import HttpUser, between, task


class ApiKeyLoadUser(HttpUser):
    wait_time = between(0.1, 0.3)

    @task
    def access_protected_endpoint(self):
        api_key = os.environ["API_KEY_LOAD_TEST_KEY"]

        with self.client.get(
            "/__load__/protected",
            headers={"Authorization": f"Bearer {api_key}"},
            catch_response=True,
        ) as response:

            response.request_meta["name"] = f"/__load__/protected [{response.status_code}]"

            if response.status_code == 200:
                if response.json().get("ok") is True:
                    response.success()
                else:
                    response.failure("Unexpected response body")

            elif response.status_code == 429:
                if response.headers.get("Retry-After"):
                    response.success()
                else:
                    response.failure("Missing Retry-After header")

            else:
                response.failure(f"Unexpected HTTP status: {response.status_code}")
