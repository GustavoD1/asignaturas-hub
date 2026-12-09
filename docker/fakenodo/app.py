from itertools import count

from flask import Flask, jsonify, request

DEPOSITIONS_PATH = "/api/deposit/depositions"


def create_app(): # permite que cada test de depósitos arranque con su propio almacén vacío
    app = Flask(__name__)
    depositions = {}
    deposition_ids = count(1)
    file_contents = {}

    @app.get("/health") # para comprobar que fakenodo está funcionando 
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
        if depositions.pop(deposition_id, None) is None:
            return jsonify({"message": "Deposition not found."}), 404
        file_contents.pop(deposition_id, None) # para liberar el contenido asociado cuando se borre el depósito
        return "", 204

    @app.post(f"{DEPOSITIONS_PATH}/<int:deposition_id>/files")
    def upload_file(deposition_id):
        deposition = depositions.get(deposition_id)
        if deposition is None:
            return jsonify({"message": "Deposition not found."}), 404

        name = request.form.get("name", "").strip()
        uploaded_file = request.files.get("file")
        if not name or uploaded_file is None:
            return jsonify({"message": "Expected multipart fields 'name' and 'file'."}), 400

        contents = uploaded_file.read()
        file_info = {"filename": name, "filesize": len(contents)}

        files = file_contents.setdefault(deposition_id, {})
        files[name] = contents
        deposition["files"] = [
            {"filename": filename, "filesize": len(data)}
            for filename, data in files.items()
        ]

        return jsonify(file_info), 201


    @app.post(f"{DEPOSITIONS_PATH}/<int:deposition_id>/actions/publish")
    def publish_deposition(deposition_id):
        """
            Busca el depósito, lee el nombre y el archivo del formulario, guarda su contenido y actualiza la lista de archivos del depósito. 
            Devuelve 201 con el nombre y el tamaño.
        """
        deposition = depositions.get(deposition_id)
        if deposition is None:
            return jsonify({"message": "Deposition not found."}), 404

        deposition.setdefault("doi", f"10.0000/fakenodo.{deposition_id}")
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

    return app


app = create_app()