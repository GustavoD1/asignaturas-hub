import os
import random
from urllib.parse import urlsplit

from locust import HttpUser, TaskSet, between, task
from locust.exception import StopUser
from splent_framework.environment.host import get_host_for_locust_testing
from splent_framework.locust.common import get_csrf_token

# Seeded account. Only read traffic is issued on its behalf.
SEEDED_EMAIL = "user1@example.com"
SEEDED_PASSWORD = "1234"


class DatasetBehavior(TaskSet):
    """Browsing traffic over the dataset feature.

    Covers public DOI pages, the secured REST API, authenticated
    dataset pages and archive downloads for all dataset types.

    Write operations are deliberately excluded.
    """

    def on_start(self):
        api_key = os.environ.get("DATASET_API_LOAD_TEST_KEY")

        if not api_key:
            raise RuntimeError("DATASET_API_LOAD_TEST_KEY environment variable is required.")

        self.api_headers = {"Authorization": f"Bearer {api_key}"}

        self.dataset_ids = []
        self.dois = []
        self.download_paths = []

        self.login()
        self.discover_catalog()
        self.discover_downloads()

    def login(self):
        response = self.client.get("/login", name="/login [GET]")

        try:
            csrf_token = get_csrf_token(response)
        except ValueError:
            print("Could not read the CSRF token from the login form")
            raise StopUser()

        response = self.client.post(
            "/login",
            name="/login [POST]",
            data={
                "email": SEEDED_EMAIL,
                "password": SEEDED_PASSWORD,
                "csrf_token": csrf_token,
            },
        )

        if response.status_code != 200:
            print(f"Login failed: {response.status_code}")
            raise StopUser()

    def discover_catalog(self):
        """Discover published dataset IDs and DOIs through the REST API."""

        with self.client.get(
            "/api/v1/datasets/",
            name="/api/v1/datasets/",
            headers=self.api_headers,
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Dataset API listing failed: {response.status_code}")
                raise StopUser()

            try:
                payload = response.json()
                items = payload["items"]

                self.dataset_ids = [item["dataset_id"] for item in items]

                self.dois = [
                    item["doi"].split("/doi/", 1)[1].strip("/") for item in items if "/doi/" in (item.get("doi") or "")
                ]

            except (ValueError, KeyError, TypeError, AttributeError):
                response.failure("Invalid dataset catalog")
                raise StopUser()

            if not self.dataset_ids:
                response.failure("No published datasets found")
                raise StopUser()

            if len(self.dois) != len(self.dataset_ids):
                response.failure("Published datasets have missing or invalid DOIs")
                raise StopUser()

    def discover_downloads(self):
        """Discover the actual download URLs provided by Explore."""

        with self.client.get(
            "/explore",
            name="/explore [GET]",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure("Could not open Explore")
                raise StopUser()

            try:
                csrf_token = get_csrf_token(response)
            except ValueError:
                response.failure("Could not read Explore CSRF token")
                raise StopUser()

        with self.client.post(
            "/explore",
            name="/explore [POST]",
            json={
                "csrf_token": csrf_token,
                "query": "",
                "publication_type": "any",
                "sorting": "newest",
            },
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Explore discovery failed: {response.status_code}")
                raise StopUser()

            try:
                items = response.json()

                downloads = {}

                for item in items:
                    dataset_id = item.get("id")

                    if dataset_id not in self.dataset_ids:
                        continue

                    download_url = item.get("download")

                    if not download_url:
                        continue

                    path = urlsplit(download_url).path

                    if path.startswith(("/dataset/download/", "/asignatura/download/")):
                        downloads[dataset_id] = path

                if set(downloads) != set(self.dataset_ids):
                    response.failure("Missing download links for published datasets")
                    raise StopUser()

                self.download_paths = list(downloads.values())

            except (ValueError, TypeError, AttributeError):
                response.failure("Invalid Explore response")
                raise StopUser()

    def _api_get(self, path, name, params=None):
        """Perform an authenticated API request."""

        with self.client.get(
            path,
            name=name,
            headers=self.api_headers,
            params=params,
            catch_response=True,
        ) as response:
            if response.status_code == 200:
                try:
                    payload = response.json()
                except ValueError:
                    response.failure("API response is not valid JSON")
                    return

                expected_field = "dataset_id" if name == "/api/v1/datasets/[id]" else "items"

                if not isinstance(payload, dict) or expected_field not in payload:
                    response.failure("Unexpected API response structure")
                    return

                response.success()

            elif response.status_code == 429:
                response.request_meta["name"] = f"{name} [429]"

                try:
                    retry_after = int(response.headers.get("Retry-After", "0"))
                except ValueError:
                    retry_after = 0

                if retry_after > 0:
                    response.success()
                else:
                    response.failure("Invalid or missing Retry-After header")

            else:
                response.failure(f"Unexpected HTTP status: {response.status_code}")

    @task(6)
    def view_dataset_by_doi(self):
        doi = random.choice(self.dois)

        response = self.client.get(
            f"/doi/{doi}/",
            name="/doi/[doi]/",
        )

        if response.status_code != 200:
            print(f"Dataset DOI page failed: {response.status_code}")

    @task(4)
    def list_own_datasets(self):
        response = self.client.get(
            "/dataset/list",
            name="/dataset/list",
        )

        if response.status_code != 200:
            print(f"Dataset list failed: {response.status_code}")

    @task(3)
    def api_list_datasets(self):
        self._api_get(
            "/api/v1/datasets/",
            name="/api/v1/datasets/",
        )

    @task(3)
    def api_get_dataset(self):
        dataset_id = random.choice(self.dataset_ids)

        self._api_get(
            f"/api/v1/datasets/{dataset_id}",
            name="/api/v1/datasets/[id]",
        )

    @task(3)
    def api_search_datasets(self):
        query = random.choice(["dataset", "model", "software", ""])

        self._api_get(
            "/api/v1/search",
            name="/api/v1/search",
            params={"q": query},
        )

    @task(2)
    def open_upload_form(self):
        response = self.client.get(
            "/dataset/upload",
            name="/dataset/upload [GET]",
        )

        if response.status_code != 200:
            print(f"Dataset upload form failed: {response.status_code}")

    @task(1)
    def download_dataset(self):
        """Download a dataset using its actual public download URL."""

        path = random.choice(self.download_paths)

        if path.startswith("/asignatura/download/"):
            name = "/asignatura/download/[id]"
        else:
            name = "/dataset/download/[id]"

        response = self.client.get(path, name=name)

        if response.status_code != 200:
            print(f"Dataset download failed: {path} " f"({response.status_code})")


class DatasetUser(HttpUser):
    tasks = [DatasetBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
