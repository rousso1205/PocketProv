import subprocess
from pathlib import Path
from shutil import copytree
from typing import Any

import pytest

from pocket_platform.config import AppSettings, FileInputSettings, FpocketSettings
from pocket_platform.exceptions import (
    ArtifactWriteError,
    DockerCliUnavailableError,
    DockerDaemonUnavailableError,
    DockerFpocketMissingOutputError,
    DockerFpocketNonZeroExitError,
    DockerFpocketStagingError,
    DockerFpocketTimeoutError,
    DockerImageUnavailableError,
    FpocketInvalidInputError,
)
from pocket_platform.fpocket.docker_runner import DockerFpocketRunner, build_fpocket_runner
from pocket_platform.fpocket.runner import FpocketRunner
from pocket_platform.jobs.artifacts import load_manifest
from pocket_platform.jobs.manager import JobManager

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "fpocket"


def test_successful_docker_execution_stages_input_and_parses_output(tmp_path: Path) -> None:
    manager = make_manager(tmp_path / "jobs with spaces")
    workspace = manager.create_job("job-1")
    structure = save_target(manager)
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((command, kwargs))
        assert kwargs["shell"] is False
        mount_arg = command[4]
        assert str(workspace.directories["fpocket"] / "docker_work") in mount_arg
        assert mount_arg.endswith(":/workdir")
        assert command == [
            "docker",
            "run",
            "--rm",
            "-v",
            mount_arg,
            "fpocket/fpocket:4.2.3",
            "fpocket",
            "-f",
            "/workdir/target.pdb",
            "--test",
        ]
        output_directory = workspace.directories["fpocket"] / "docker_work" / "target_out"
        copytree(FIXTURE_DIR / "target_out", output_directory)
        return subprocess.CompletedProcess(command, 0, "ok", "")

    result = DockerFpocketRunner(manager.settings, manager, run_command=fake_run).run(
        job_id="job-1",
        structure_artifact=structure,
    )

    assert len(calls) == 1
    assert result.run_result.return_code == 0
    assert result.run_result.candidates[0].candidate_id == "pocket1"
    assert not result.run_result.output_directory.path.is_absolute()
    assert all(not artifact.path.is_absolute() for artifact in result.parse_result.source_files)
    manifest = load_manifest(workspace.job_directory)
    manifest_ids = {artifact.artifact_id for artifact in manifest}
    assert "fpocket:docker:staged_input" in manifest_ids
    assert "fpocket:docker:stdout" in manifest_ids
    assert "fpocket:docker:stderr" in manifest_ids
    assert "fpocket:pocket1:vertices" in manifest_ids
    assert "pull" not in calls[0][0]


def test_preflight_checks_docker_daemon_image_help_input_and_workdir(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)
    calls: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        assert kwargs["shell"] is False
        return subprocess.CompletedProcess(command, 0, "ok", "")

    result = DockerFpocketRunner(manager.settings, manager, run_command=fake_run).preflight(
        job_id="job-1",
        structure_artifact=structure,
    )

    assert result.docker_cli_available is True
    assert calls == [
        ["docker", "info"],
        ["docker", "image", "inspect", "fpocket/fpocket:4.2.3"],
        ["docker", "run", "--rm", "fpocket/fpocket:4.2.3", "fpocket", "--help"],
    ]
    assert all("pull" not in command for command in calls)


def test_preflight_cli_unavailable_raises_typed_error(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(command[0])

    with pytest.raises(DockerCliUnavailableError):
        DockerFpocketRunner(manager.settings, manager, run_command=fake_run).preflight(
            job_id="job-1",
            structure_artifact=structure,
        )


def test_preflight_daemon_unavailable_raises_typed_error(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, "", "daemon down")

    with pytest.raises(DockerDaemonUnavailableError):
        DockerFpocketRunner(manager.settings, manager, run_command=fake_run).preflight(
            job_id="job-1",
            structure_artifact=structure,
        )


def test_preflight_image_unavailable_raises_typed_error(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)
    calls = 0

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        nonlocal calls
        calls += 1
        return subprocess.CompletedProcess(command, 1 if calls == 2 else 0, "", "missing image")

    with pytest.raises(DockerImageUnavailableError):
        DockerFpocketRunner(manager.settings, manager, run_command=fake_run).preflight(
            job_id="job-1",
            structure_artifact=structure,
        )


def test_container_timeout_raises_typed_error(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(command, timeout=1.0)

    with pytest.raises(DockerFpocketTimeoutError):
        DockerFpocketRunner(manager.settings, manager, run_command=fake_run).run(
            job_id="job-1",
            structure_artifact=structure,
        )


def test_nonzero_container_exit_preserves_stream_artifacts_and_raises(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    workspace = manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 2, "stdout", "stderr")

    with pytest.raises(DockerFpocketNonZeroExitError):
        DockerFpocketRunner(manager.settings, manager, run_command=fake_run).run(
            job_id="job-1",
            structure_artifact=structure,
        )

    manifest_ids = {artifact.artifact_id for artifact in load_manifest(workspace.job_directory)}
    assert "fpocket:docker:stdout" in manifest_ids
    assert "fpocket:docker:stderr" in manifest_ids


def test_missing_docker_output_raises_typed_error(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    structure = save_target(manager)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(DockerFpocketMissingOutputError):
        DockerFpocketRunner(manager.settings, manager, run_command=fake_run).run(
            job_id="job-1",
            structure_artifact=structure,
        )


def test_invalid_non_pdb_input_is_rejected(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    workspace = manager.create_job("job-1")
    artifact = manager.save_input_file("job-1", "target.cif", b"data_target\n")

    with pytest.raises(FpocketInvalidInputError):
        DockerFpocketRunner(manager.settings, manager).run(
            job_id=workspace.job_id,
            structure_artifact=artifact,
        )


def test_staging_failure_removes_incomplete_input(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manager = make_manager(tmp_path)
    workspace = manager.create_job("job-1")
    structure = save_target(manager)
    staged = workspace.directories["fpocket"] / "docker_work" / "target.pdb"

    def fake_atomic_write(destination: Path, content: bytes) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"incomplete")
        raise ArtifactWriteError("failed write")

    monkeypatch.setattr(
        "pocket_platform.fpocket.docker_runner.atomic_write_bytes",
        fake_atomic_write,
    )

    with pytest.raises(DockerFpocketStagingError):
        DockerFpocketRunner(manager.settings, manager).run(
            job_id="job-1",
            structure_artifact=structure,
        )

    assert not staged.exists()


def test_build_runner_preserves_native_default(tmp_path: Path) -> None:
    settings = AppSettings(
        file_inputs=FileInputSettings(job_root_directory=tmp_path / "jobs"),
        fpocket=FpocketSettings(runner_mode="native"),
    )
    runner = build_fpocket_runner(settings, JobManager(settings))

    assert isinstance(runner, FpocketRunner)


def make_manager(job_root: Path) -> JobManager:
    settings = AppSettings(
        file_inputs=FileInputSettings(job_root_directory=job_root),
        fpocket=FpocketSettings(
            runner_mode="docker",
            docker_executable_path=Path("docker"),
            docker_image="fpocket/fpocket:4.2.3",
            docker_work_directory="/workdir",
            executable_path=Path("fpocket"),
            timeout_seconds=5.0,
            extra_arguments=("--test",),
            retain_raw_output=True,
        ),
    )
    return JobManager(settings)


def save_target(manager: JobManager) -> Any:
    return manager.save_input_file(
        "job-1",
        "target.pdb",
        (FIXTURE_DIR / "target.pdb").read_bytes(),
    )
