from itertools import count

from flask import Flask, jsonify, request

DEPOSITIONS_PATH = "/api/deposit/depositions"


def create_app(): # permite que cada test de depósitos arranque con su propio almacén vacío
    app = Flask(__name__)
    depositions = {}
    deposition_ids = count(1)

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "service": "fakenodo"}), 200

    @app.post(DEPOSITIONS_PATH, strict_slashes=False)
    def create_deposition():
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
        if depositions.pop(deposition_id, None) is None:
            return jsonify({"message": "Deposition not found."}), 404
        return "", 204

    return app


app = create_app()