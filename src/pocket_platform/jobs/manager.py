"""Creation and persistence of local analysis job workspaces."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import (
    DuplicateArtifactIdError,
    MissingJobError,
    UnsafeFilenameError,
)
from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    create_file_artifact,
    load_manifest,
    sha256_bytes,
    unique_destination,
)
from pocket_platform.jobs.input_validation import validate_uploaded_file
from pocket_platform.schemas.common import FileArtifact

JOB_SUBDIRECTORIES: tuple[str, ...] = (
    "input",
    "grobid",
    "literature",
    "structure",
    "fpocket",
    "mapping",
    "matching",
    "grid",
    "report",
)
JOB_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


@dataclass(frozen=True)
class JobWorkspace:
    """Internal absolute workspace paths for one local analysis job."""

    job_id: str
    job_directory: Path
    directories: dict[str, Path]


class JobManager:
    """Manage local job directories, uploaded inputs, and artifact manifests."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.job_root_directory = settings.file_inputs.job_root_directory

    def generate_job_id(self) -> str:
        """Generate an opaque unique job identifier."""

        return uuid4().hex

    def create_job(self, job_id: str | None = None) -> JobWorkspace:
        """Create a job directory tree without deleting any existing job."""

        resolved_job_id = job_id or self.generate_job_id()
        _validate_job_id(resolved_job_id)
        job_directory = self.job_root_directory / resolved_job_id
        directories = {name: job_directory / name for name in JOB_SUBDIRECTORIES}
        for directory in directories.values():
            directory.mkdir(parents=True, exist_ok=True)
        return JobWorkspace(
            job_id=resolved_job_id,
            job_directory=job_directory,
            directories=directories,
        )

    def require_job(self, job_id: str) -> JobWorkspace:
        """Return an existing job workspace or raise a typed missing-job error."""

        _validate_job_id(job_id)
        job_directory = self.job_root_directory / job_id
        if not job_directory.exists() or not job_directory.is_dir():
            raise MissingJobError(f"job does not exist: {job_id}")
        directories = {name: job_directory / name for name in JOB_SUBDIRECTORIES}
        return JobWorkspace(
            job_id=job_id,
            job_directory=job_directory,
            directories=directories,
        )

    def save_input_file(
        self,
        job_id: str,
        filename: str,
        content: bytes,
        *,
        provenance: str = "user_upload",
        artifact_id: str | None = None,
    ) -> FileArtifact:
        """Validate and atomically save an uploaded input for a job.

        The returned artifact uses a path relative to the job directory, not the
        absolute local filesystem path.
        """

        workspace = self.require_job(job_id)
        validated = validate_uploaded_file(filename, content, self.settings.file_inputs)
        destination = unique_destination(workspace.directories["input"], validated.safe_filename)
        resolved_artifact_id = artifact_id or f"input:{destination.name}"
        self._ensure_artifact_id_available(workspace.job_directory, resolved_artifact_id)

        checksum = sha256_bytes(validated.content)
        from pocket_platform.jobs.artifacts import atomic_write_bytes

        atomic_write_bytes(destination, validated.content)
        artifact = create_file_artifact(
            job_directory=workspace.job_directory,
            saved_path=destination,
            artifact_type=validated.input_type,
            provenance=provenance,
            artifact_id=resolved_artifact_id,
            sha256=checksum,
            generated_by="pocket_platform.jobs",
        )
        add_artifact_to_manifest(workspace.job_directory, artifact)
        return artifact

    def load_artifact_manifest(self, job_id: str) -> list[FileArtifact]:
        """Load the persisted artifact manifest for an existing job."""

        workspace = self.require_job(job_id)
        return load_manifest(workspace.job_directory)

    def _ensure_artifact_id_available(self, job_directory: Path, artifact_id: str) -> None:
        existing_ids = {
            item.artifact_id for item in load_manifest(job_directory) if item.artifact_id
        }
        if artifact_id in existing_ids:
            raise DuplicateArtifactIdError(f"duplicate artifact_id: {artifact_id}")


def _validate_job_id(job_id: str) -> None:
    if not JOB_ID_PATTERN.fullmatch(job_id):
        raise UnsafeFilenameError("job_id must be an opaque basename-like identifier")
