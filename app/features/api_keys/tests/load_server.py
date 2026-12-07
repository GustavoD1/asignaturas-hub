"""Temporary HTTP server for API key load testing."""

import os
from uuid import uuid4

from flask import jsonify

from app import create_app
from app.features.api_keys.decorators import require_api_key
from app.features.api_keys.services import ApiKeyService
from app.features.auth.repositories import UserRepository

os.environ.setdefault("SPLENT_APP", "app")

app = create_app("testing")

if not app.config.get("TESTING"):
    raise RuntimeError("Load tests must use the testing environment.")

app.config.update(
    API_KEY_RATE_LIMIT_MAX_REQUESTS=10,
    API_KEY_RATE_LIMIT_WINDOW_SECONDS=60,
)


@app.get("/__load__/protected")
@require_api_key("read:datasets")
def protected():
    return jsonify({"ok": True})


if __name__ == "__main__":
    with app.app_context():
        user = UserRepository().create(
            email=f"load-test-{uuid4().hex}@example.com",
            password="temporary-test-password",
        )

        _, plain_key = ApiKeyService().create_key(
            user_id=user.id,
            name="Locust test key",
            scopes=["read:datasets"],
        )

    print("\nCopia este comando en la terminal de Locust:\n")
    print(f"export API_KEY_LOAD_TEST_KEY='{plain_key}'\n", flush=True)

    app.run(
        host="127.0.0.1",
        port=5055,
        threaded=True,
        use_reloader=False,
    )
