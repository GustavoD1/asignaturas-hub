import unittest
from io import BytesIO

import pytest
from fakenodo_app import create_app
from tempfile import TemporaryDirectory

pytestmark = pytest.mark.integration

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

    def test_uploads_file_and_lists_it_on_the_deposition(self):
        created = self.client.post(DEPOSITIONS_URL, json={})
        self.assertEqual(created.status_code, 201)
        deposition_url = f"{DEPOSITIONS_URL}/{created.get_json()['id']}"
        contents = b"features\n    Root\n"

        response = self.client.post(
            f"{deposition_url}/files",
            data={
                "name": "model.uvl",
                "file": (BytesIO(contents), "local-name.uvl"),
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 201)
        expected_file = {"filename": "model.uvl", "filesize": len(contents)}
        self.assertEqual(response.get_json(), expected_file)

        response = self.client.get(deposition_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["files"], [expected_file])

    def test_rejects_upload_without_file(self):
        created = self.client.post(DEPOSITIONS_URL, json={})
        deposition_url = f"{DEPOSITIONS_URL}/{created.get_json()['id']}"

        response = self.client.post(
            f"{deposition_url}/files",
            data={"name": "model.uvl"},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get(deposition_url).get_json()["files"], [])

    def test_rejects_upload_to_unknown_deposition(self):
        response = self.client.post(
            f"{DEPOSITIONS_URL}/999999/files",
            data={
                "name": "model.uvl",
                "file": (BytesIO(b"features\n    Root\n"), "model.uvl"),
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 404)

    def test_publishes_deposition_and_exposes_doi_on_retrieval(self):
        created = self.client.post(
            DEPOSITIONS_URL,
            json={"metadata": {"title": "Dataset to publish"}},
        )
        self.assertEqual(created.status_code, 201)
        deposition_url = f"{DEPOSITIONS_URL}/{created.get_json()['id']}"

        uploaded = self.client.post(
            f"{deposition_url}/files",
            data={
                "name": "model.uvl",
                "file": (BytesIO(b"features\n    Root\n"), "model.uvl"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(uploaded.status_code, 201)

        publish_url = f"{deposition_url}/actions/publish"
        published = self.client.post(publish_url)

        self.assertEqual(published.status_code, 202)
        self.assertTrue(published.get_json()["submitted"])
        doi = published.get_json()["doi"]
        self.assertTrue(doi.startswith("10.0000/fakenodo."))

        retrieved = self.client.get(deposition_url)
        self.assertEqual(retrieved.status_code, 200)
        self.assertEqual(retrieved.get_json()["doi"], doi)
        self.assertEqual(retrieved.get_json()["files"], [uploaded.get_json()])

        retried = self.client.post(publish_url)
        self.assertEqual(retried.status_code, 202)
        self.assertEqual(retried.get_json()["doi"], doi)

    def test_assigns_distinct_dois_to_distinct_depositions(self):
        dois = []

        for title in ("First dataset", "Second dataset"):
            created = self.client.post(
                DEPOSITIONS_URL,
                json={"metadata": {"title": title}},
            )
            self.assertEqual(created.status_code, 201)
            deposition_id = created.get_json()["id"]

            published = self.client.post(f"{DEPOSITIONS_URL}/{deposition_id}/actions/publish")

            self.assertEqual(published.status_code, 202)
            dois.append(published.get_json()["doi"])

        self.assertNotEqual(dois[0], dois[1])

    def test_rejects_publication_of_unknown_deposition(self):
        response = self.client.post(f"{DEPOSITIONS_URL}/999999/actions/publish")

        self.assertEqual(response.status_code, 404)

    def test_updates_published_metadata_without_changing_doi_or_files(self):
        created = self.client.post(
            DEPOSITIONS_URL,
            json={"metadata": {"title": "Original title", "upload_type": "dataset"}},
        )
        self.assertEqual(created.status_code, 201)
        deposition_url = f"{DEPOSITIONS_URL}/{created.get_json()['id']}"

        uploaded = self.client.post(
            f"{deposition_url}/files",
            data={
                "name": "model.uvl",
                "file": (BytesIO(b"features\n    Root\n"), "model.uvl"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(uploaded.status_code, 201)

        published = self.client.post(f"{deposition_url}/actions/publish")
        self.assertEqual(published.status_code, 202)
        doi = published.get_json()["doi"]

        updated = self.client.put(
            deposition_url,
            json={"metadata": {"title": "Updated title"}},
        )
        self.assertEqual(updated.status_code, 200)

        retrieved = self.client.get(deposition_url)
        self.assertEqual(retrieved.status_code, 200)
        deposition = retrieved.get_json()

        self.assertEqual(updated.get_json(), deposition)
        self.assertEqual(
            deposition["metadata"],
            {"title": "Updated title", "upload_type": "dataset"},
        )
        self.assertEqual(deposition["doi"], doi)
        self.assertEqual(deposition["files"], [uploaded.get_json()])
        self.assertTrue(deposition["submitted"])

    def test_rejects_invalid_metadata_updates(self):
        created = self.client.post(
            DEPOSITIONS_URL,
            json={"metadata": {"title": "Original title"}},
        )
        self.assertEqual(created.status_code, 201)
        original = created.get_json()
        deposition_url = f"{DEPOSITIONS_URL}/{original['id']}"

        invalid_payloads = (
            [],
            {},
            {"metadata": "invalid"},
            {"metadata": {"title": "Updated title"}, "files": []},
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.put(deposition_url, json=payload)

                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.client.get(deposition_url).get_json(), original)

    def test_rejects_metadata_update_for_unknown_deposition(self):
        response = self.client.put(
            f"{DEPOSITIONS_URL}/999999",
            json={"metadata": {"title": "Updated title"}},
        )

        self.assertEqual(response.status_code, 404)

    def test_creates_version_draft_with_shared_concept_doi_and_independent_data(self):
        metadata = {"title": "Original title", "creators": [{"name": "Original author"}]}
        created = self.client.post(DEPOSITIONS_URL, json={"metadata": metadata})
        self.assertEqual(created.status_code, 201)
        original_url = f"{DEPOSITIONS_URL}/{created.get_json()['id']}"

        original_contents = b"features\n    Root\n"
        uploaded = self.client.post(
            f"{original_url}/files",
            data={
                "name": "model.uvl",
                "file": (BytesIO(original_contents), "model.uvl"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(uploaded.status_code, 201)

        published = self.client.post(f"{original_url}/actions/publish")
        self.assertEqual(published.status_code, 202)
        original = published.get_json()
        self.assertTrue(original["conceptdoi"].startswith("10.0000/fakenodo.concept."))
        self.assertNotEqual(original["conceptdoi"], original["doi"])

        version = self.client.post(f"{original_url}/actions/newversion")
        self.assertEqual(version.status_code, 201)
        draft_url = version.get_json()["links"]["latest_draft"]

        retrieved = self.client.get(draft_url)
        self.assertEqual(retrieved.status_code, 200)
        draft = retrieved.get_json()

        self.assertNotEqual(draft["id"], original["id"])
        self.assertEqual(draft["conceptdoi"], original["conceptdoi"])
        self.assertEqual(draft["metadata"], metadata)
        self.assertEqual(draft["files"], original["files"])
        self.assertFalse(draft["submitted"])
        self.assertNotIn("doi", draft)

        updated = self.client.put(
            draft_url,
            json={"metadata": {"title": "Draft title"}},
        )
        self.assertEqual(updated.status_code, 200)

        replacement = self.client.post(
            f"{draft_url}/files",
            data={
                "name": "model.uvl",
                "file": (BytesIO(b"features\n    Root\n        Child\n"), "model.uvl"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(replacement.status_code, 201)
        self.assertNotEqual(replacement.get_json(), uploaded.get_json())

        updated_draft = self.client.get(draft_url).get_json()
        self.assertEqual(updated_draft["metadata"]["title"], "Draft title")
        self.assertEqual(updated_draft["files"], [replacement.get_json()])
        self.assertEqual(self.client.get(original_url).get_json(), original)

    def test_rejects_new_version_of_unpublished_deposition(self):
        created = self.client.post(DEPOSITIONS_URL, json={})
        self.assertEqual(created.status_code, 201)
        deposition_id = created.get_json()["id"]

        response = self.client.post(f"{DEPOSITIONS_URL}/{deposition_id}/actions/newversion")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.get(DEPOSITIONS_URL).get_json(), [created.get_json()])

    def test_rejects_new_version_of_unknown_deposition(self):
        response = self.client.post(f"{DEPOSITIONS_URL}/999999/actions/newversion")

        self.assertEqual(response.status_code, 404)

    def test_publishes_changed_files_with_new_doi_and_preserves_previous_version(self):
        created = self.client.post(DEPOSITIONS_URL, json={})
        self.assertEqual(created.status_code, 201)
        original_url = f"{DEPOSITIONS_URL}/{created.get_json()['id']}"

        original_contents = b"features\n    Root\n"
        changed_contents = b"features\n    Main\n"
        self.assertEqual(len(original_contents), len(changed_contents))

        uploaded = self.client.post(
            f"{original_url}/files",
            data={
                "name": "model.uvl",
                "file": (BytesIO(original_contents), "model.uvl"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(uploaded.status_code, 201)

        published = self.client.post(f"{original_url}/actions/publish")
        self.assertEqual(published.status_code, 202)
        original = published.get_json()

        blocked_upload = self.client.post(
            f"{original_url}/files",
            data={
                "name": "another.uvl",
                "file": (BytesIO(changed_contents), "another.uvl"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(blocked_upload.status_code, 409)

        version = self.client.post(f"{original_url}/actions/newversion")
        self.assertEqual(version.status_code, 201)
        draft_url = version.get_json()["links"]["latest_draft"]

        replacement = self.client.post(
            f"{draft_url}/files",
            data={
                "name": "model.uvl",
                "file": (BytesIO(changed_contents), "model.uvl"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(replacement.status_code, 201)

        published_version = self.client.post(f"{draft_url}/actions/publish")
        self.assertEqual(published_version.status_code, 202)
        new_version = published_version.get_json()

        self.assertTrue(new_version["submitted"])
        self.assertNotEqual(new_version["doi"], original["doi"])
        self.assertEqual(new_version["conceptdoi"], original["conceptdoi"])
        self.assertEqual(new_version["files"], [replacement.get_json()])

        self.assertEqual(self.client.delete(original_url).status_code, 409)

        retrieved_original = self.client.get(original_url)
        self.assertEqual(retrieved_original.status_code, 200)
        self.assertEqual(retrieved_original.get_json(), original)

        retrieved_version = self.client.get(draft_url)
        self.assertEqual(retrieved_version.status_code, 200)
        self.assertEqual(retrieved_version.get_json(), new_version)

    def test_rejects_version_publication_after_metadata_only_change(self):
        created = self.client.post(DEPOSITIONS_URL, json={"metadata": {"title": "Original"}})
        self.assertEqual(created.status_code, 201)
        original_url = f"{DEPOSITIONS_URL}/{created.get_json()['id']}"

        published = self.client.post(f"{original_url}/actions/publish")
        self.assertEqual(published.status_code, 202)
        original = published.get_json()

        version = self.client.post(f"{original_url}/actions/newversion")
        self.assertEqual(version.status_code, 201)
        draft_url = version.get_json()["links"]["latest_draft"]

        updated = self.client.put(draft_url, json={"metadata": {"title": "Updated"}})
        self.assertEqual(updated.status_code, 200)

        rejected = self.client.post(f"{draft_url}/actions/publish")
        self.assertEqual(rejected.status_code, 409)

        draft = self.client.get(draft_url).get_json()
        self.assertFalse(draft["submitted"])
        self.assertNotIn("doi", draft)
        self.assertEqual(self.client.get(original_url).get_json(), original)

    def test_record_becomes_available_after_publication(self):
        metadata = {"title": "Public record"}
        created = self.client.post(DEPOSITIONS_URL, json={"metadata": metadata})
        self.assertEqual(created.status_code, 201)
        deposition_id = created.get_json()["id"]
        record_url = f"/records/{deposition_id}"

        self.assertEqual(self.client.get(record_url).status_code, 404)

        published = self.client.post(f"{DEPOSITIONS_URL}/{deposition_id}/actions/publish")
        self.assertEqual(published.status_code, 202)

        record = self.client.get(record_url)
        self.assertEqual(record.status_code, 200)
        self.assertEqual(record.get_json(), published.get_json())

    def test_unknown_record_returns_404(self):
        response = self.client.get("/records/999999")

        self.assertEqual(response.status_code, 404)


    def test_persists_records_files_versions_and_id_counter_when_reopened(self):
        with TemporaryDirectory() as directory:
            database_path = f"{directory}/fakenodo.sqlite3"
            client = create_app(database_path).test_client()

            created = client.post(DEPOSITIONS_URL, json={"metadata": {"title": "Original"}})
            self.assertEqual(created.status_code, 201)
            original_id = created.get_json()["id"]
            original_url = f"{DEPOSITIONS_URL}/{original_id}"

            uploaded = client.post(
                f"{original_url}/files",
                data={"name": "model.uvl", "file": (BytesIO(b"Root"), "model.uvl")},
                content_type="multipart/form-data",
            )
            self.assertEqual(uploaded.status_code, 201)

            published = client.post(f"{original_url}/actions/publish")
            self.assertEqual(published.status_code, 202)
            original = published.get_json()

            version = client.post(f"{original_url}/actions/newversion")
            self.assertEqual(version.status_code, 201)
            draft_url = version.get_json()["links"]["latest_draft"]

            discarded = client.post(DEPOSITIONS_URL, json={})
            self.assertEqual(discarded.status_code, 201)
            discarded_id = discarded.get_json()["id"]
            self.assertEqual(client.delete(f"{DEPOSITIONS_URL}/{discarded_id}").status_code, 204)

            reopened = create_app(database_path).test_client()
            record = reopened.get(f"/records/{original_id}")
            self.assertEqual(record.status_code, 200)
            self.assertEqual(record.get_json(), original)

            unchanged = reopened.post(f"{draft_url}/actions/publish")
            self.assertEqual(unchanged.status_code, 409)

            replacement = reopened.post(
                f"{draft_url}/files",
                data={"name": "model.uvl", "file": (BytesIO(b"Main"), "model.uvl")},
                content_type="multipart/form-data",
            )
            self.assertEqual(replacement.status_code, 201)

            new_version = reopened.post(f"{draft_url}/actions/publish")
            self.assertEqual(new_version.status_code, 202)
            self.assertNotEqual(new_version.get_json()["doi"], original["doi"])
            self.assertEqual(new_version.get_json()["conceptdoi"], original["conceptdoi"])

            next_deposition = reopened.post(DEPOSITIONS_URL, json={})
            self.assertEqual(next_deposition.status_code, 201)
            self.assertGreater(next_deposition.get_json()["id"], discarded_id)

    def test_independent_databases_do_not_reuse_dois_for_the_same_id(self):
        publications = []

        for _ in range(2):
            client = create_app().test_client()
            created = client.post(DEPOSITIONS_URL, json={})
            self.assertEqual(created.status_code, 201)
            deposition_id = created.get_json()["id"]

            published = client.post(f"{DEPOSITIONS_URL}/{deposition_id}/actions/publish")
            self.assertEqual(published.status_code, 202)
            publications.append(published.get_json())

        first, second = publications
        self.assertEqual(first["id"], second["id"])
        self.assertNotEqual(first["doi"], second["doi"])
        self.assertNotEqual(first["conceptdoi"], second["conceptdoi"])
