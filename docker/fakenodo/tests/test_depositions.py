import unittest

from app import create_app

DEPOSITIONS_URL = "/api/deposit/depositions"


class DepositionTests(unittest.TestCase):
    def setUp(self):
        app = create_app()
        app.config["TESTING"] = True
        self.client = app.test_client()

    def test_lists_no_depositions_initially(self):
        response = self.client.get(DEPOSITIONS_URL)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), [])

    def test_creates_lists_and_retrieves_deposition(self):
        metadata = {"title": "Test dataset", "upload_type": "dataset"}

        response = self.client.post(DEPOSITIONS_URL, json={"metadata": metadata})

        self.assertEqual(response.status_code, 201)
        deposition = response.get_json()
        self.assertIsInstance(deposition["id"], int)
        self.assertEqual(deposition["metadata"], metadata)
        self.assertEqual(deposition["files"], [])
        self.assertFalse(deposition["submitted"])

        response = self.client.get(DEPOSITIONS_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), [deposition])

        response = self.client.get(f"{DEPOSITIONS_URL}/{deposition['id']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), deposition)

    def test_deletes_deposition(self):
        response = self.client.post(DEPOSITIONS_URL, json={"metadata": {"title": "Draft"}})
        self.assertEqual(response.status_code, 201)
        deposition_url = f"{DEPOSITIONS_URL}/{response.get_json()['id']}"

        response = self.client.delete(deposition_url)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.data, b"")

        self.assertEqual(self.client.get(deposition_url).status_code, 404)
        self.assertEqual(self.client.delete(deposition_url).status_code, 404)
        self.assertEqual(self.client.get(DEPOSITIONS_URL).get_json(), [])

    def test_rejects_invalid_metadata(self):
        response = self.client.post(DEPOSITIONS_URL, json={"metadata": "invalid"})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get(DEPOSITIONS_URL).get_json(), [])