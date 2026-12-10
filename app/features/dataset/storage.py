import os
from pathlib import Path


def dataset_upload_dir(user_id: int, dataset_id: int) -> Path:
    return Path(os.getenv("WORKING_DIR", "")) / "uploads" / f"user_{user_id}" / f"dataset_{dataset_id}"
