import unittest

from app import app


class HealthTests(unittest.TestCase):
    def test_health_returns_service_status(self):
        with app.test_client() as client:
            response = client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"status": "ok", "service": "fakenodo"},
        )
