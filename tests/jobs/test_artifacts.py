import hashlib
from pathlib import Path

import pytest

from pocket_platform.exceptions import ArtifactWriteError, DuplicateArtifactIdError
from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
    load_manifest,
    manifest_path,
    save_manifest,
    sha256_bytes,
    unique_destination,
)


def test_sha256_checksum_matches_hashlib() -> None:
    content = b"%PDF-1.7\nbody"

    assert sha256_bytes(content) == hashlib.sha256(content).hexdigest()


def test_manifest_persistence_uses_file_artifacts(tmp_path: Path) -> None:
    job_directory = tmp_path / "data" / "jobs" / "job-1"
    saved_path = job_directory / "input" / "paper.pdf"
    saved_path.parent.mkdir(parents=True)
    saved_path.write_bytes(b"%PDF-1.7\n")
    artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=saved_path,
        artifact_type="pdf",
        provenance="user_upload",
        artifact_id="input:paper.pdf",
        sha256=sha256_bytes(b"%PDF-1.7\n"),
    )

    save_manifest(job_directory, [artifact])
    loaded = load_manifest(job_directory)

    assert manifest_path(job_directory).exists()
    assert loaded == [artifact]
    assert not loaded[0].path.is_absolute()


def test_duplicate_artifact_id_is_rejected(tmp_path: Path) -> None:
    job_directory = tmp_path / "data" / "jobs" / "job-1"
    saved_path = job_directory / "input" / "paper.pdf"
    saved_path.parent.mkdir(parents=True)
    saved_path.write_bytes(b"%PDF-1.7\n")
    artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=saved_path,
        artifact_type="pdf",
        provenance="user_upload",
        artifact_id="input:paper.pdf",
    )

    add_artifact_to_manifest(job_directory, artifact)
    with pytest.raises(DuplicateArtifactIdError):
        add_artifact_to_manifest(job_directory, artifact)


def test_unique_destination_suffixes_duplicate_filename(tmp_path: Path) -> None:
    directory = tmp_path / "input"
    directory.mkdir()
    (directory / "paper.pdf").write_bytes(b"old")

    destination = unique_destination(directory, "paper.pdf")

    assert destination.name == "paper-1.pdf"


def test_atomic_write_failure_cleans_temporary_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    destination = tmp_path / "input" / "paper.pdf"

    def fail_replace(self: Path, target: Path) -> Path:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(Path, "replace", fail_replace)

    with pytest.raises(ArtifactWriteError):
        atomic_write_bytes(destination, b"%PDF-1.7\n")

    assert not list(destination.parent.glob("*.tmp"))
