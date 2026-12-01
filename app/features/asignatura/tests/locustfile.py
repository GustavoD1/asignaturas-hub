from locust import HttpUser, TaskSet, between, task

from splent_framework.environment.host import get_host_for_locust_testing


class AsignaturaBehavior(TaskSet):
    @task
    def index(self):
        response = self.client.get("/asignatura")
        if response.status_code != 200:
            print(f"Asignatura index failed: {response.status_code}")


class AsignaturaUser(HttpUser):
    tasks = [AsignaturaBehavior]
    wait_time = between(5, 9)
    host = get_host_for_locust_testing()
