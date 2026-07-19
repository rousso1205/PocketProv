import subprocess
from pathlib import Path
from shutil import copytree
from typing import Any

import pytest

from pocket_platform.config import AppSettings, FileInputSettings, FpocketSettings
from pocket_platform.exceptions import (
    FpocketExecutableUnavailableError,
    FpocketInvalidInputError,
    FpocketMissingOutputError,
    FpocketNonZeroExitError,
    FpocketTimeoutError,
)
from pocket_platform.fpocket.runner import FpocketRunner, command_contains_absolute_path
from pocket_platform.jobs.artifacts import load_manifest
from pocket_platform.jobs.manager import JobManager
from pocket_platform.schemas.common import FileArtifact

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "fpocket"


def test_successful_mocked_fpocket_execution_creates_artifacts_and_candidates(
    tmp_path: Path,
) -> None:
    manager = make_manager(tmp_path)
    workspace = manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs["shell"] is False
        assert isinstance(command, list)
        copytree(FIXTURE_DIR / "target_out", Path(kwargs["cwd"]) / "target_out")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    result = FpocketRunner(
        manager.settings,
        manager,
        run_command=fake_run,
    ).run(job_id="job-1", structure_artifact=structure)

    assert result.run_result.return_code == 0
    assert result.run_result.candidates[0].candidate_id == "pocket1"
    assert result.run_result.stdout_artifact is not None
    assert result.run_result.stderr_artifact is not None
    assert not result.run_result.output_directory.path.is_absolute()
    assert not command_contains_absolute_path(result.run_result.command)
    manifest_ids = {artifact.artifact_id for artifact in load_manifest(workspace.job_directory)}
    assert "fpocket:stdout" in manifest_ids
    assert "fpocket:pocket1:atoms" in manifest_ids
    assert "fpocket:pocket1:vertices" in manifest_ids


def test_executable_unavailable_raises_typed_error(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(command[0])

    with pytest.raises(FpocketExecutableUnavailableError):
        FpocketRunner(manager.settings, manager, run_command=fake_run).run(
            job_id="job-1",
            structure_artifact=structure,
        )


def test_timeout_raises_typed_error(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(command, timeout=1.0)

    with pytest.raises(FpocketTimeoutError):
        FpocketRunner(manager.settings, manager, run_command=fake_run).run(
            job_id="job-1",
            structure_artifact=structure,
        )


def test_non_zero_exit_preserves_stream_artifacts_and_raises(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    workspace = manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 2, "stdout", "stderr")

    with pytest.raises(FpocketNonZeroExitError):
        FpocketRunner(manager.settings, manager, run_command=fake_run).run(
            job_id="job-1",
            structure_artifact=structure,
        )

    manifest_ids = {artifact.artifact_id for artifact in load_manifest(workspace.job_directory)}
    assert "fpocket:stdout" in manifest_ids
    assert "fpocket:stderr" in manifest_ids


def test_missing_output_directory_raises_typed_error(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(FpocketMissingOutputError):
        FpocketRunner(manager.settings, manager, run_command=fake_run).run(
            job_id="job-1",
            structure_artifact=structure,
        )


def test_missing_expected_files_raises_typed_error(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        output = Path(kwargs["cwd"]) / "target_out"
        output.mkdir()
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(FpocketMissingOutputError):
        FpocketRunner(manager.settings, manager, run_command=fake_run).run(
            job_id="job-1",
            structure_artifact=structure,
        )


def test_invalid_non_pdb_input_is_rejected(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    workspace = manager.create_job("job-1")
    path = workspace.job_directory / "input" / "target.cif"
    path.parent.mkdir(exist_ok=True)
    path.write_text("data_target\n", encoding="utf-8")
    artifact = FileArtifact(
        path=Path("input") / "target.cif",
        artifact_type="mmcif",
        provenance="test",
        artifact_id="input:target.cif",
    )
    from pocket_platform.jobs.artifacts import add_artifact_to_manifest

    add_artifact_to_manifest(workspace.job_directory, artifact)

    with pytest.raises(FpocketInvalidInputError):
        FpocketRunner(manager.settings, manager).run(job_id="job-1", structure_artifact=artifact)


def make_manager(tmp_path: Path) -> JobManager:
    settings = AppSettings(
        file_inputs=FileInputSettings(job_root_directory=tmp_path / "jobs"),
        fpocket=FpocketSettings(
            executable_path=Path("fpocket"),
            timeout_seconds=5.0,
            extra_arguments=("--test",),
            retain_raw_output=True,
        ),
    )
    return JobManager(settings)


def save_target(manager: JobManager) -> FileArtifact:
    return manager.save_input_file(
        "job-1",
        "target.pdb",
        (FIXTURE_DIR / "target.pdb").read_bytes(),
    )
