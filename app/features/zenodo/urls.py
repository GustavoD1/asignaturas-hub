import os
from urllib.parse import urlsplit


def get_zenodo_api_url():
    if os.getenv("FLASK_ENV", "development") == "production":
        default_url = "https://zenodo.org/api/deposit/depositions"
    else:
        default_url = "https://sandbox.zenodo.org/api/deposit/depositions"

    return os.getenv("ZENODO_API_URL", default_url)


def get_zenodo_record_url(deposition_id):
    api_url = urlsplit(get_zenodo_api_url())

    if api_url.hostname == "fakenodo":
        return f"/fakenodo/records/{deposition_id}"

    return f"{api_url.scheme}://{api_url.netloc}/records/{deposition_id}"
