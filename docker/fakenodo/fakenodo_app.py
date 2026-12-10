from copy import deepcopy
from itertools import count

from flask import Flask, jsonify, request

DEPOSITIONS_PATH = "/api/deposit/depositions"


def create_app():  # permite que cada test de depósitos arranque con su propio almacén vacío
    app = Flask(__name__)
    depositions = {}
    deposition_ids = count(1)
    file_contents = {}
    version_sources = {}  # registro que relaciona cada borrador con la versión de la que parte

    @app.get("/health")  # para comprobar que fakenodo está funcionando
    def health():
        return jsonify({"status": "ok", "service": "fakenodo"}), 200

    @app.post(DEPOSITIONS_PATH, strict_slashes=False)
    def create_deposition():
        """
        Lee el JSON, comprueba que los metadatos sean un objeto y toma el siguiente ID con next(deposition_ids).
        Guarda el borrador con submitted: False y devuelve 201.
        """
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"message": "Expected a JSON object."}), 400

        metadata = payload.get("metadata", {})
        if not isinstance(metadata, dict):
            return jsonify({"message": "Expected metadata to be a JSON object."}), 400

        deposition_id = next(deposition_ids)
        deposition = {
            "id": deposition_id,
            "metadata": metadata,
            "files": [],
            "submitted": False,
        }
        depositions[deposition_id] = deposition
        return jsonify(deposition), 201

    @app.get(DEPOSITIONS_PATH, strict_slashes=False)
    def list_depositions():
        return jsonify(list(depositions.values()))

    @app.get(f"{DEPOSITIONS_PATH}/<int:deposition_id>")
    def get_deposition(deposition_id):
        deposition = depositions.get(deposition_id)
        if deposition is None:
            return jsonify({"message": "Deposition not found."}), 404
        return jsonify(deposition)

    @app.delete(f"{DEPOSITIONS_PATH}/<int:deposition_id>")
    def delete_deposition(deposition_id):
        deposition = depositions.get(deposition_id)
        if deposition is None:
            return jsonify({"message": "Deposition not found."}), 404

        if deposition["submitted"]:
            return jsonify({"message": "Published depositions cannot be deleted."}), 409

        del depositions[deposition_id]
        file_contents.pop(deposition_id, None)
        version_sources.pop(deposition_id, None)
        return "", 204

    @app.post(f"{DEPOSITIONS_PATH}/<int:deposition_id>/files")
    def upload_file(deposition_id):
        deposition = depositions.get(deposition_id)
        if deposition is None:
            return jsonify({"message": "Deposition not found."}), 404

        if deposition["submitted"]:
            return jsonify({"message": "Create a version draft to change published files."}), 409

        name = request.form.get("name", "").strip()
        uploaded_file = request.files.get("file")
        if not name or uploaded_file is None:
            return jsonify({"message": "Expected multipart fields 'name' and 'file'."}), 400

        contents = uploaded_file.read()
        file_info = {"filename": name, "filesize": len(contents)}

        files = file_contents.setdefault(deposition_id, {})
        files[name] = contents
        deposition["files"] = [{"filename": filename, "filesize": len(data)} for filename, data in files.items()]

        return jsonify(file_info), 201

    @app.post(f"{DEPOSITIONS_PATH}/<int:deposition_id>/actions/publish")
    def publish_deposition(deposition_id):
        deposition = depositions.get(deposition_id)
        if deposition is None:
            return jsonify({"message": "Deposition not found."}), 404

        if deposition["submitted"]:
            return jsonify(deposition), 202

        source_id = version_sources.get(deposition_id)
        if source_id is not None and file_contents[deposition_id] == file_contents.get(source_id, {}):
            return jsonify({"message": "Change at least one file before publishing a new version."}), 409

        deposition.setdefault("doi", f"10.0000/fakenodo.{deposition_id}")
        deposition.setdefault("conceptdoi", f"10.0000/fakenodo.concept.{deposition_id}")
        deposition["submitted"] = True

        return jsonify(deposition), 202

    @app.put(f"{DEPOSITIONS_PATH}/<int:deposition_id>")
    def update_deposition_metadata(deposition_id):
        deposition = depositions.get(deposition_id)
        if deposition is None:
            return jsonify({"message": "Deposition not found."}), 404

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) != {"metadata"}:
            return jsonify({"message": "Expected an object with a 'metadata' field."}), 400

        metadata = payload["metadata"]
        if not isinstance(metadata, dict):
            return jsonify({"message": "Expected metadata to be a JSON object."}), 400

        deposition["metadata"].update(metadata)
        return jsonify(deposition), 200

    @app.post(f"{DEPOSITIONS_PATH}/<int:deposition_id>/actions/newversion")
    def create_new_version(deposition_id):
        deposition = depositions.get(deposition_id)
        if deposition is None:
            return jsonify({"message": "Deposition not found."}), 404

        if not deposition["submitted"]:
            return jsonify({"message": "Only published depositions can be versioned."}), 409

        draft_id = next(deposition_ids)
        draft = {
            "id": draft_id,
            "metadata": deepcopy(deposition["metadata"]),
            "files": deepcopy(deposition["files"]),
            "submitted": False,
            "conceptdoi": deposition["conceptdoi"],
        }
        depositions[draft_id] = draft
        file_contents[draft_id] = file_contents.get(deposition_id, {}).copy()
        version_sources[draft_id] = deposition_id

        response = dict(deposition)
        response["links"] = {
            "latest_draft": f"{request.url_root.rstrip('/')}{DEPOSITIONS_PATH}/{draft_id}",
        }
        return jsonify(response), 201

    @app.get("/records/<int:deposition_id>")
    def get_published_record(deposition_id):
        deposition = depositions.get(deposition_id)
        if deposition is None or not deposition["submitted"]:
            return jsonify({"message": "Published record not found."}), 404

        return jsonify(deposition)

    return app


app = create_app()
