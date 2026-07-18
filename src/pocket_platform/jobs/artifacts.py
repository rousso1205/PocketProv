"""Atomic file persistence and per-job artifact manifest management."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from pocket_platform.exceptions import ArtifactWriteError, DuplicateArtifactIdError
from pocket_platform.schemas.common import FileArtifact

MANIFEST_RELATIVE_PATH = Path("report") / "artifact_manifest.json"


def sha256_bytes(content: bytes) -> str:
    """Return the SHA-256 checksum for persisted input bytes."""

    return hashlib.sha256(content).hexdigest()


def atomic_write_bytes(destination: Path, content: bytes) -> None:
    """Write bytes via a same-directory temporary file and atomic replacement."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        temporary_path.write_bytes(content)
        temporary_path.replace(destination)
    except OSError as error:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError as cleanup_error:
            msg = (
                f"failed to write artifact {destination.name}; additionally failed to clean "
                f"temporary file {temporary_path.name}: {cleanup_error}"
            )
            raise ArtifactWriteError(msg) from error
        msg = f"failed to write artifact {destination.name}: {error}"
        raise ArtifactWriteError(msg) from error


def unique_destination(directory: Path, filename: str) -> Path:
    """Return a non-existing destination path, suffixing duplicate basenames."""

    candidate = directory / filename
    if not candidate.exists():
        return candidate

    path = Path(filename)
    stem = path.stem
    suffix = path.suffix
    counter = 1
    while True:
        candidate = directory / f"{stem}-{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def create_file_artifact(
    *,
    job_directory: Path,
    saved_path: Path,
    artifact_type: str,
    provenance: str,
    artifact_id: str,
    sha256: str | None = None,
    generated_by: str | None = None,
) -> FileArtifact:
    """Create a user-facing artifact with a job-relative path.

    Absolute local paths stay internal to job services. The returned
    `FileArtifact.path` is relative to `job_directory` so reports can be shared
    without exposing the user's filesystem layout.
    """

    try:
        relative_path = saved_path.relative_to(job_directory)
    except ValueError as error:
        msg = "artifact path must be inside the job directory"
        raise ArtifactWriteError(msg) from error

    return FileArtifact(
        path=relative_path,
        artifact_type=artifact_type,
        provenance=provenance,
        artifact_id=artifact_id,
        sha256=sha256,
        generated_by=generated_by,
    )


def manifest_path(job_directory: Path) -> Path:
    """Return the per-job artifact manifest path."""

    return job_directory / MANIFEST_RELATIVE_PATH


def load_manifest(job_directory: Path) -> list[FileArtifact]:
    """Load a job artifact manifest, returning an empty manifest when absent."""

    path = manifest_path(job_directory)
    if not path.exists():
        return []
    raw_items = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw_items, list):
        msg = "artifact manifest must contain a JSON list"
        raise ArtifactWriteError(msg)
    return [FileArtifact.model_validate(item) for item in raw_items]


def save_manifest(job_directory: Path, artifacts: list[FileArtifact]) -> None:
    """Persist the job artifact manifest atomically."""

    data = json.dumps(
        [artifact.model_dump(mode="json") for artifact in artifacts],
        indent=2,
        sort_keys=True,
    ).encode("utf-8")
    atomic_write_bytes(manifest_path(job_directory), data)


def add_artifact_to_manifest(job_directory: Path, artifact: FileArtifact) -> None:
    """Append an artifact to the manifest while preventing duplicate IDs."""

    artifacts = load_manifest(job_directory)
    existing_ids = {item.artifact_id for item in artifacts if item.artifact_id}
    if artifact.artifact_id and artifact.artifact_id in existing_ids:
        raise DuplicateArtifactIdError(f"duplicate artifact_id: {artifact.artifact_id}")
    artifacts.append(artifact)
    save_manifest(job_directory, artifacts)
