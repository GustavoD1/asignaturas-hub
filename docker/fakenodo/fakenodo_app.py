import json
import os
import sqlite3
from functools import wraps
from threading import Lock
from uuid import uuid4

from flask import Flask, jsonify, request

DEPOSITIONS_PATH = "/api/deposit/depositions"

SCHEMA = """
CREATE TABLE IF NOT EXISTS depositions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    metadata TEXT NOT NULL,
    doi TEXT,
    conceptdoi TEXT,
    source_id INTEGER REFERENCES depositions(id)
);

CREATE TABLE IF NOT EXISTS deposition_files (
    deposition_id INTEGER NOT NULL REFERENCES depositions(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    contents BLOB NOT NULL,
    PRIMARY KEY (deposition_id, filename)
);
"""


def create_app(database_path=":memory:"):
    app = Flask(__name__)
    database = sqlite3.connect(database_path, check_same_thread=False)
    database.row_factory = sqlite3.Row
    database.execute("PRAGMA foreign_keys = ON")
    database.executescript(SCHEMA)
    lock = Lock()

    def transaction(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            with lock, database:
                database.execute("BEGIN IMMEDIATE")
                return view(*args, **kwargs)

        return wrapped

    def find_deposition(deposition_id):
        return database.execute(
            "SELECT * FROM depositions WHERE id = ?",
            (deposition_id,),
        ).fetchone()

    def serialize_deposition(row):
        files = database.execute(
            """
            SELECT filename, length(contents) AS filesize
            FROM deposition_files
            WHERE deposition_id = ?
            ORDER BY rowid
            """,
            (row["id"],),
        )
        deposition = {
            "id": row["id"],
            "metadata": json.loads(row["metadata"]),
            "files": [dict(file) for file in files],
            "submitted": row["doi"] is not None,
        }
        for field in ("doi", "conceptdoi"):
            if row[field] is not None:
                deposition[field] = row[field]

        return deposition

    def file_contents(deposition_id):
        return dict(
            database.execute(
                "SELECT filename, contents FROM deposition_files WHERE deposition_id = ?",
                (deposition_id,),
            ).fetchall()
        )

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "service": "fakenodo"}), 200

    @app.post(DEPOSITIONS_PATH, strict_slashes=False)
    @transaction
    def create_deposition():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"message": "Expected a JSON object."}), 400

        metadata = payload.get("metadata", {})
        if not isinstance(metadata, dict):
            return jsonify({"message": "Expected metadata to be a JSON object."}), 400

        cursor = database.execute(
            "INSERT INTO depositions (metadata) VALUES (?)",
            (json.dumps(metadata),),
        )
        return jsonify(serialize_deposition(find_deposition(cursor.lastrowid))), 201

    @app.get(DEPOSITIONS_PATH, strict_slashes=False)
    @transaction
    def list_depositions():
        rows = database.execute("SELECT * FROM depositions ORDER BY id").fetchall()
        return jsonify([serialize_deposition(row) for row in rows])

    @app.get(f"{DEPOSITIONS_PATH}/<int:deposition_id>")
    @transaction
    def get_deposition(deposition_id):
        row = find_deposition(deposition_id)
        if row is None:
            return jsonify({"message": "Deposition not found."}), 404
        return jsonify(serialize_deposition(row))

    @app.delete(f"{DEPOSITIONS_PATH}/<int:deposition_id>")
    @transaction
    def delete_deposition(deposition_id):
        row = find_deposition(deposition_id)
        if row is None:
            return jsonify({"message": "Deposition not found."}), 404

        if row["doi"] is not None:
            return jsonify({"message": "Published depositions cannot be deleted."}), 409

        database.execute("DELETE FROM depositions WHERE id = ?", (deposition_id,))
        return "", 204

    @app.post(f"{DEPOSITIONS_PATH}/<int:deposition_id>/files")
    @transaction
    def upload_file(deposition_id):
        row = find_deposition(deposition_id)
        if row is None:
            return jsonify({"message": "Deposition not found."}), 404

        if row["doi"] is not None:
            return jsonify({"message": "Create a version draft to change published files."}), 409

        name = request.form.get("name", "").strip()
        uploaded_file = request.files.get("file")
        if not name or uploaded_file is None:
            return jsonify({"message": "Expected multipart fields 'name' and 'file'."}), 400

        contents = uploaded_file.read()
        database.execute(
            """
            INSERT INTO deposition_files (deposition_id, filename, contents)
            VALUES (?, ?, ?)
            ON CONFLICT (deposition_id, filename)
            DO UPDATE SET contents = excluded.contents
            """,
            (deposition_id, name, contents),
        )
        return jsonify({"filename": name, "filesize": len(contents)}), 201

    @app.post(f"{DEPOSITIONS_PATH}/<int:deposition_id>/actions/publish")
    @transaction
    def publish_deposition(deposition_id):
        row = find_deposition(deposition_id)
        if row is None:
            return jsonify({"message": "Deposition not found."}), 404

        if row["doi"] is not None:
            return jsonify(serialize_deposition(row)), 202

        source_id = row["source_id"]
        if source_id is not None and file_contents(deposition_id) == file_contents(source_id):
            return jsonify({"message": "Change at least one file before publishing a new version."}), 409

        doi = f"10.0000/fakenodo.{uuid4().hex}"
        conceptdoi = row["conceptdoi"] or f"10.0000/fakenodo.concept.{uuid4().hex}"
        database.execute(
            "UPDATE depositions SET doi = ?, conceptdoi = ? WHERE id = ?",
            (doi, conceptdoi, deposition_id),
        )
        return jsonify(serialize_deposition(find_deposition(deposition_id))), 202

    @app.put(f"{DEPOSITIONS_PATH}/<int:deposition_id>")
    @transaction
    def update_deposition_metadata(deposition_id):
        row = find_deposition(deposition_id)
        if row is None:
            return jsonify({"message": "Deposition not found."}), 404

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) != {"metadata"}:
            return jsonify({"message": "Expected an object with a 'metadata' field."}), 400

        metadata = payload["metadata"]
        if not isinstance(metadata, dict):
            return jsonify({"message": "Expected metadata to be a JSON object."}), 400

        updated_metadata = json.loads(row["metadata"])
        updated_metadata.update(metadata)
        database.execute(
            "UPDATE depositions SET metadata = ? WHERE id = ?",
            (json.dumps(updated_metadata), deposition_id),
        )
        return jsonify(serialize_deposition(find_deposition(deposition_id))), 200

    @app.post(f"{DEPOSITIONS_PATH}/<int:deposition_id>/actions/newversion")
    @transaction
    def create_new_version(deposition_id):
        row = find_deposition(deposition_id)
        if row is None:
            return jsonify({"message": "Deposition not found."}), 404

        if row["doi"] is None:
            return jsonify({"message": "Only published depositions can be versioned."}), 409

        cursor = database.execute(
            "INSERT INTO depositions (metadata, conceptdoi, source_id) VALUES (?, ?, ?)",
            (row["metadata"], row["conceptdoi"], deposition_id),
        )
        draft_id = cursor.lastrowid
        database.execute(
            """
            INSERT INTO deposition_files (deposition_id, filename, contents)
            SELECT ?, filename, contents
            FROM deposition_files
            WHERE deposition_id = ?
            ORDER BY rowid
            """,
            (draft_id, deposition_id),
        )

        response = serialize_deposition(row)
        response["links"] = {
            "latest_draft": f"{request.url_root.rstrip('/')}{DEPOSITIONS_PATH}/{draft_id}",
        }
        return jsonify(response), 201

    @app.get("/records/<int:deposition_id>")
    @transaction
    def get_published_record(deposition_id):
        row = find_deposition(deposition_id)
        if row is None or row["doi"] is None:
            return jsonify({"message": "Published record not found."}), 404

        return jsonify(serialize_deposition(row))

    return app


app = create_app(os.getenv("FAKENODO_DATABASE_PATH", ":memory:"))
