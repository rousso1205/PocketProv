import hashlib
from pathlib import Path

import pytest

from pocket_platform.config import AppSettings, FileInputSettings
from pocket_platform.exceptions import (
    DuplicateArtifactIdError,
    MissingJobError,
    UnsafeFilenameError,
)
from pocket_platform.jobs.manager import JOB_SUBDIRECTORIES, JobManager


def make_manager(tmp_path: Path) -> JobManager:
    settings = AppSettings(
        file_inputs=FileInputSettings(
            maximum_pdf_size_mb=1,
            maximum_structure_size_mb=1,
            job_root_directory=tmp_path / "data" / "jobs",
        )
    )
    return JobManager(settings)


def test_job_directory_creation(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)

    workspace = manager.create_job("job-1")

    assert workspace.job_directory == tmp_path / "data" / "jobs" / "job-1"
    for name in JOB_SUBDIRECTORIES:
        assert workspace.directories[name].is_dir()


def test_unique_job_id_generation(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)

    first = manager.generate_job_id()
    second = manager.generate_job_id()

    assert first != second
    assert first
    assert second


def test_missing_job_is_rejected(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)

    with pytest.raises(MissingJobError):
        manager.save_input_file("missing", "paper.pdf", b"%PDF-1.7\n")


def test_unsafe_job_id_is_rejected(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)

    with pytest.raises(UnsafeFilenameError):
        manager.create_job("..\\outside")


def test_save_input_file_creates_relative_artifact_and_manifest(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    workspace = manager.create_job("job-1")
    content = b"%PDF-1.7\nbody"

    artifact = manager.save_input_file("job-1", "paper.pdf", content)
    manifest = manager.load_artifact_manifest("job-1")

    assert artifact.path == Path("input") / "paper.pdf"
    assert not artifact.path.is_absolute()
    assert artifact.sha256 == hashlib.sha256(content).hexdigest()
    assert artifact in manifest
    assert (workspace.job_directory / artifact.path).read_bytes() == content


def test_duplicate_filename_does_not_overwrite_existing_file(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    workspace = manager.create_job("job-1")

    first = manager.save_input_file("job-1", "paper.pdf", b"%PDF-1.7\nfirst")
    second = manager.save_input_file("job-1", "paper.pdf", b"%PDF-1.7\nsecond")

    assert first.path == Path("input") / "paper.pdf"
    assert second.path == Path("input") / "paper-1.pdf"
    assert (workspace.job_directory / first.path).read_bytes() == b"%PDF-1.7\nfirst"
    assert (workspace.job_directory / second.path).read_bytes() == b"%PDF-1.7\nsecond"


def test_duplicate_artifact_id_is_rejected_before_overwrite(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    manager.save_input_file("job-1", "paper.pdf", b"%PDF-1.7\n", artifact_id="input:fixed")

    with pytest.raises(DuplicateArtifactIdError):
        manager.save_input_file("job-1", "other.pdf", b"%PDF-1.7\n", artifact_id="input:fixed")


def test_valid_structure_inputs_are_saved(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")

    pdb_artifact = manager.save_input_file(
        "job-1",
        "target.pdb",
        b"HEADER    TEST STRUCTURE\nATOM      1  N   ALA A   1\n",
    )
    cif_artifact = manager.save_input_file(
        "job-1",
        "target.cif",
        b"data_test\n_entry.id TEST\n",
    )

    assert pdb_artifact.artifact_type == "pdb"
    assert cif_artifact.artifact_type == "mmcif"
