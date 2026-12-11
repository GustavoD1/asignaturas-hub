import os
import random

from locust import HttpUser, TaskSet, between, task
from locust.exception import StopUser
from splent_framework.environment.host import get_host_for_locust_testing


class HubfileBehavior(TaskSet):
    """Traffic over the two hubfile endpoints.

    Viewing is what the dataset page does on every expand, so it is by far the
    most frequent operation; downloading a single UVL file is rarer. Both write
    an access record row, which is exactly what they do in production, and
    neither of them alters the stored files.
    """

    def on_start(self):
        api_key = os.environ.get("DATASET_API_LOAD_TEST_KEY")

        if not api_key:
            raise RuntimeError("DATASET_API_LOAD_TEST_KEY environment variable is required.")

        self.api_headers = {"Authorization": f"Bearer {api_key}"}

        self.file_ids = []
        self.discover_files()

    def discover_files(self):
        """Discover published UVL files through the secured dataset API."""

        with self.client.get(
            "/api/v1/datasets/",
            name="/api/v1/datasets/",
            headers=self.api_headers,
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Dataset API listing failed: {response.status_code}")
            else:
                try:
                    items = response.json()["items"]

                    self.file_ids = [
                        file["file_id"]
                        for item in items
                        for file in item.get("files", [])
                        if file.get("file_id") and file.get("file_name", "").lower().endswith(".uvl")
                    ]
                except (ValueError, KeyError, TypeError):
                    response.failure("Invalid dataset API response")
                else:
                    if self.file_ids:
                        response.success()
                    else:
                        response.failure("No published UVL files found")

        if not self.file_ids:
            raise StopUser()

    @task(8)
    def view_file(self):
        file_id = random.choice(self.file_ids)
        response = self.client.get(f"/file/view/{file_id}", name="/file/view/[id]")
        if response.status_code != 200:
            print(f"File view failed: {response.status_code}")
            return

        try:
            payload = response.json()
        except ValueError:
            print("File view did not return JSON")
            return

        if not payload.get("success"):
            print(f"File view reported an error: {payload.get('error')}")

    @task(2)
    def download_file(self):
        file_id = random.choice(self.file_ids)
        response = self.client.get(f"/file/download/{file_id}", name="/file/download/[id]")
        if response.status_code != 200:
            print(f"File download failed: {response.status_code}")


class HubfileUser(HttpUser):
    tasks = [HubfileBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
