import codecs
from pathlib import Path

from app.features.asignatura.models import AsignaturaDataset
from app.features.dataset.models import BaseDataset, UVLDataset
from app.features.dataset.storage import dataset_upload_dir
from app.features.explore.repositories import ExploreRepository

MAX_FILE_BYTES = 64 * 1024
MAX_DATASET_FILE_BYTES = 256 * 1024


def build_dataset_document(dataset_id: int) -> dict | None:
    """Build the current search document for a public dataset, if one exists."""
    dataset = ExploreRepository().public_datasets().filter(BaseDataset.id == dataset_id).one_or_none()
    if dataset is None:
        return None

    metadata = dataset.ds_meta_data
    document = {
        "dataset_id": dataset.id,
        "dataset_type": dataset.dataset_type,
        "title": metadata.title,
        "description": metadata.description,
        "authors": [author.to_dict() for author in metadata.authors],
        "tags": _tags(metadata.tags),
        "publication_type": metadata.publication_type.value,
        "created_at": dataset.created_at.isoformat(),
    }

    if isinstance(dataset, UVLDataset):
        document["feature_models"] = [
            {
                "filename": model.uvl_filename,
                "title": model.title,
                "description": model.description,
                "publication_doi": model.publication_doi,
                "tags": _tags(model.tags),
            }
            for feature in dataset.feature_models
            if (model := feature.fm_meta_data) is not None
        ]
        document["files"] = _file_texts(dataset, ".uvl")
    elif isinstance(dataset, AsignaturaDataset):
        document["subjects"] = [
            {"code": subject.codigo, "name": subject.nombre, "department": subject.departamento}
            for subject in dataset.asignaturas
        ]
        document["files"] = _file_texts(dataset, ".json")

    return document


def _tags(value: str | None) -> list[str]:
    return [tag for part in (value or "").split(",") if (tag := part.strip())]


def _file_texts(dataset: BaseDataset, extension: str) -> list[dict[str, str]]:
    files = []
    directory = dataset_upload_dir(dataset.user_id, dataset.id)
    try:
        upload_root = directory.parents[1].resolve()
        expected_directory = upload_root / directory.parent.name / directory.name
        if directory.resolve(strict=True) != expected_directory:
            return files
    except OSError:
        return files

    remaining = MAX_DATASET_FILE_BYTES
    for record in sorted(dataset.files(), key=lambda record: record.id):
        name = Path(record.name)
        if name.name != record.name or name.suffix.lower() != extension:
            continue
        limit = min(MAX_FILE_BYTES, remaining)
        try:
            path = (expected_directory / name).resolve(strict=True)
            if path.parent != expected_directory or not path.is_file():
                continue
            with path.open("rb") as source:
                contents = source.read(limit)
        except (OSError, ValueError):
            continue

        remaining -= len(contents)
        # A byte limit can land halfway through a UTF-8 character.
        try:
            text = codecs.getincrementaldecoder("utf-8-sig")().decode(contents, final=len(contents) < limit)
        except UnicodeDecodeError:
            text = ""
        if text.strip() and "\0" not in text:
            files.append({"name": record.name, "text": text})
        if remaining == 0:
            break
    return files
