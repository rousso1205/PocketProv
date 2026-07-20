"""Docker-backed Fpocket execution without changing native parser behavior."""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import BaseModel, Field

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import (
    ArtifactWriteError,
    DockerCliUnavailableError,
    DockerDaemonUnavailableError,
    DockerFpocketInvalidConfigurationError,
    DockerFpocketMissingOutputError,
    DockerFpocketNonZeroExitError,
    DockerFpocketStagingError,
    DockerFpocketTimeoutError,
    DockerImageUnavailableError,
    FpocketInvalidInputError,
)
from pocket_platform.fpocket.parser import parse_fpocket_output
from pocket_platform.fpocket.runner import FpocketExecutionResult, FpocketRunner
from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
    sha256_bytes,
)
from pocket_platform.jobs.manager import JobManager
from pocket_platform.schemas.common import FileArtifact
from pocket_platform.schemas.fpocket import FpocketRunResult

RunCallable = Callable[..., subprocess.CompletedProcess[str]]

STAGING_DIRECTORY_NAME = "docker_work"
SAFE_FILENAME_PATTERN = re.compile(r"[^A-Za-z0-9_.-]+")


class DockerFpocketPreflightResult(BaseModel):
    """Audit record for Docker-backed Fpocket environment checks."""

    docker_cli_available: bool
    docker_daemon_available: bool
    docker_image_available: bool
    fpocket_help_available: bool
    input_available: bool
    work_directory_writable: bool
    commands: list[list[str]] = Field(default_factory=list)


class DockerFpocketRunner:
    """Run Fpocket inside an existing local Docker image and parse raw output."""

    def __init__(
        self,
        settings: AppSettings,
        job_manager: JobManager,
        *,
        run_command: RunCallable = subprocess.run,
    ) -> None:
        self.settings = settings
        self.job_manager = job_manager
        self._run_command = run_command

    def preflight(
        self,
        *,
        job_id: str,
        structure_artifact: FileArtifact,
    ) -> DockerFpocketPreflightResult:
        """Validate Docker availability, local image presence, input, and job writability."""

        workspace = self.job_manager.require_job(job_id)
        manifest_artifact = _resolve_manifest_artifact(
            self.job_manager.load_artifact_manifest(job_id),
            structure_artifact,
        )
        source_path = _resolve_pdb_artifact_path(workspace.job_directory, manifest_artifact)
        if source_path.stat().st_size == 0:
            raise FpocketInvalidInputError("Docker Fpocket input PDB is empty")
        staging_directory = workspace.directories["fpocket"] / STAGING_DIRECTORY_NAME
        _ensure_writable_directory(staging_directory)

        commands: list[list[str]] = []
        docker = str(self.settings.fpocket.docker_executable_path)
        image = self.settings.fpocket.docker_image
        _validate_docker_settings(self.settings)

        info_command = [docker, "info"]
        commands.append(_stored_docker_command(info_command))
        _run_preflight_command(
            self._run_command,
            info_command,
            timeout=self.settings.fpocket.timeout_seconds,
            missing_error=DockerCliUnavailableError("Docker CLI is unavailable"),
            nonzero_error=DockerDaemonUnavailableError("Docker daemon is unavailable"),
        )

        image_command = [docker, "image", "inspect", image]
        commands.append(_stored_docker_command(image_command))
        _run_preflight_command(
            self._run_command,
            image_command,
            timeout=self.settings.fpocket.timeout_seconds,
            missing_error=DockerCliUnavailableError("Docker CLI is unavailable"),
            nonzero_error=DockerImageUnavailableError(
                f"configured Fpocket Docker image is not available locally: {image}"
            ),
        )

        help_command = [docker, "run", "--rm", image, "fpocket", "--help"]
        commands.append(_stored_docker_command(help_command))
        _run_preflight_command(
            self._run_command,
            help_command,
            timeout=self.settings.fpocket.timeout_seconds,
            missing_error=DockerCliUnavailableError("Docker CLI is unavailable"),
            nonzero_error=DockerImageUnavailableError(
                "configured Docker image cannot invoke fpocket --help"
            ),
        )

        return DockerFpocketPreflightResult(
            docker_cli_available=True,
            docker_daemon_available=True,
            docker_image_available=True,
            fpocket_help_available=True,
            input_available=True,
            work_directory_writable=True,
            commands=commands,
        )

    def run(self, *, job_id: str, structure_artifact: FileArtifact) -> FpocketExecutionResult:
        """Execute Docker-backed Fpocket and return the existing parser's output model."""

        _validate_docker_settings(self.settings)
        workspace = self.job_manager.require_job(job_id)
        manifest_artifact = _resolve_manifest_artifact(
            self.job_manager.load_artifact_manifest(job_id),
            structure_artifact,
        )
        source_path = _resolve_pdb_artifact_path(workspace.job_directory, manifest_artifact)
        staging_directory = workspace.directories["fpocket"] / STAGING_DIRECTORY_NAME
        staged_path = _stage_input_for_docker(
            job_directory=workspace.job_directory,
            staging_directory=staging_directory,
            source_path=source_path,
            source_artifact=manifest_artifact,
        )
        output_directory = staging_directory / f"{staged_path.stem}_out"
        command = _docker_fpocket_command(
            docker_executable=self.settings.fpocket.docker_executable_path,
            host_work_directory=staging_directory,
            container_work_directory=self.settings.fpocket.docker_work_directory,
            docker_image=self.settings.fpocket.docker_image,
            input_filename=staged_path.name,
            extra_arguments=self.settings.fpocket.extra_arguments,
        )
        stored_command = _stored_fpocket_command(
            docker_executable=self.settings.fpocket.docker_executable_path,
            container_work_directory=self.settings.fpocket.docker_work_directory,
            docker_image=self.settings.fpocket.docker_image,
            input_filename=staged_path.name,
            extra_arguments=self.settings.fpocket.extra_arguments,
        )

        start = time.perf_counter()
        try:
            completed = self._run_command(
                command,
                cwd=workspace.directories["fpocket"],
                capture_output=True,
                text=True,
                timeout=self.settings.fpocket.timeout_seconds,
                shell=False,
            )
        except FileNotFoundError as error:
            raise DockerCliUnavailableError("Docker CLI is unavailable") from error
        except subprocess.TimeoutExpired as error:
            raise DockerFpocketTimeoutError("Docker-backed Fpocket execution timed out") from error
        duration = time.perf_counter() - start

        stdout_artifact = _write_text_artifact(
            job_directory=workspace.job_directory,
            path=workspace.directories["fpocket"] / "docker_fpocket_stdout.txt",
            text=completed.stdout or "",
            artifact_type="fpocket_stdout",
            artifact_id="fpocket:docker:stdout",
            provenance="Docker-backed Fpocket stdout",
        )
        stderr_artifact = _write_text_artifact(
            job_directory=workspace.job_directory,
            path=workspace.directories["fpocket"] / "docker_fpocket_stderr.txt",
            text=completed.stderr or "",
            artifact_type="fpocket_stderr",
            artifact_id="fpocket:docker:stderr",
            provenance="Docker-backed Fpocket stderr",
        )
        if completed.returncode != 0:
            raise DockerFpocketNonZeroExitError(
                f"Docker-backed Fpocket exited with return code {completed.returncode}"
            )
        if not output_directory.exists():
            raise DockerFpocketMissingOutputError(
                "Docker-backed Fpocket did not produce the expected output directory"
            )
        output_artifact = create_file_artifact(
            job_directory=workspace.job_directory,
            saved_path=output_directory,
            artifact_type="fpocket_output_directory",
            provenance="Docker-backed Fpocket raw output directory",
            artifact_id="fpocket:docker:output_directory",
            generated_by="pocket_platform.fpocket.docker",
        )
        add_artifact_to_manifest(workspace.job_directory, output_artifact)
        parse_result = parse_fpocket_output(
            output_directory=output_directory,
            job_directory=workspace.job_directory,
            output_directory_artifact=output_artifact,
        )
        run_result = FpocketRunResult(
            command=stored_command,
            return_code=completed.returncode,
            stdout_artifact=stdout_artifact,
            stderr_artifact=stderr_artifact,
            output_directory=output_artifact,
            candidates=parse_result.candidates,
        )
        return FpocketExecutionResult(
            run_result=run_result,
            parse_result=parse_result,
            duration_seconds=duration,
        )


def build_fpocket_runner(
    settings: AppSettings,
    job_manager: JobManager,
    *,
    run_command: RunCallable = subprocess.run,
) -> FpocketRunner | DockerFpocketRunner:
    """Build the configured Fpocket runner while preserving native default behavior."""

    if settings.fpocket.runner_mode == "native":
        return FpocketRunner(settings, job_manager, run_command=run_command)
    return DockerFpocketRunner(settings, job_manager, run_command=run_command)


def _docker_fpocket_command(
    *,
    docker_executable: Path,
    host_work_directory: Path,
    container_work_directory: str,
    docker_image: str,
    input_filename: str,
    extra_arguments: Sequence[str],
) -> list[str]:
    host_mount = str(host_work_directory.resolve())
    container_input = f"{container_work_directory.rstrip('/')}/{input_filename}"
    return [
        str(docker_executable),
        "run",
        "--rm",
        "-v",
        f"{host_mount}:{container_work_directory}",
        docker_image,
        "fpocket",
        "-f",
        container_input,
        *extra_arguments,
    ]


def _stored_fpocket_command(
    *,
    docker_executable: Path,
    container_work_directory: str,
    docker_image: str,
    input_filename: str,
    extra_arguments: Sequence[str],
) -> list[str]:
    container_input = f"{container_work_directory.rstrip('/')}/{input_filename}"
    return [
        _safe_executable_label(docker_executable),
        "run",
        "--rm",
        "-v",
        f"{Path('fpocket') / STAGING_DIRECTORY_NAME}:{container_work_directory}",
        docker_image,
        "fpocket",
        "-f",
        container_input,
        *extra_arguments,
    ]


def _stage_input_for_docker(
    *,
    job_directory: Path,
    staging_directory: Path,
    source_path: Path,
    source_artifact: FileArtifact,
) -> Path:
    safe_name = _safe_staged_filename(source_artifact.path.name)
    staged_path = staging_directory / safe_name
    try:
        content = source_path.read_bytes()
        atomic_write_bytes(staged_path, content)
        source_label = source_artifact.artifact_id or str(source_artifact.path)
        artifact = create_file_artifact(
            job_directory=job_directory,
            saved_path=staged_path,
            artifact_type="fpocket_staged_input",
            provenance=f"Docker staging copy of {source_label}",
            artifact_id="fpocket:docker:staged_input",
            sha256=sha256_bytes(content),
            generated_by="pocket_platform.fpocket.docker",
        )
        add_artifact_to_manifest(job_directory, artifact)
    except ArtifactWriteError as error:
        _cleanup_staging_file(staged_path)
        raise DockerFpocketStagingError("failed to stage PDB input for Docker Fpocket") from error
    except OSError as error:
        _cleanup_staging_file(staged_path)
        raise DockerFpocketStagingError("failed to stage PDB input for Docker Fpocket") from error
    return staged_path


def _cleanup_staging_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        raise DockerFpocketStagingError(
            f"failed to clean incomplete Docker staging file: {path.name}"
        ) from error


def _resolve_manifest_artifact(
    manifest: list[FileArtifact],
    requested_artifact: FileArtifact,
) -> FileArtifact:
    if requested_artifact.artifact_id:
        for artifact in manifest:
            if artifact.artifact_id == requested_artifact.artifact_id:
                return artifact
        raise FpocketInvalidInputError(
            f"source artifact is not present in the job manifest: {requested_artifact.artifact_id}"
        )
    for artifact in manifest:
        if artifact.path == requested_artifact.path:
            return artifact
    raise FpocketInvalidInputError("source artifact is not present in the job manifest")


def _resolve_pdb_artifact_path(job_directory: Path, artifact: FileArtifact) -> Path:
    if artifact.artifact_type != "pdb":
        raise FpocketInvalidInputError("Docker Fpocket runner accepts only validated PDB artifacts")
    if artifact.path.is_absolute():
        raise FpocketInvalidInputError("Docker Fpocket artifact path must be job-relative")
    candidate = (job_directory / artifact.path).resolve()
    root = job_directory.resolve()
    try:
        candidate.relative_to(root)
    except ValueError as error:
        msg = "Docker Fpocket artifact path escapes the job directory"
        raise FpocketInvalidInputError(msg) from error
    if not candidate.exists():
        msg = f"Docker Fpocket input artifact file is missing: {artifact.path}"
        raise FpocketInvalidInputError(msg)
    return candidate


def _write_text_artifact(
    *,
    job_directory: Path,
    path: Path,
    text: str,
    artifact_type: str,
    artifact_id: str,
    provenance: str,
) -> FileArtifact:
    content = text.encode("utf-8")
    atomic_write_bytes(path, content)
    artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=path,
        artifact_type=artifact_type,
        provenance=provenance,
        artifact_id=artifact_id,
        sha256=sha256_bytes(content),
        generated_by="pocket_platform.fpocket.docker",
    )
    add_artifact_to_manifest(job_directory, artifact)
    return artifact


def _run_preflight_command(
    run_command: RunCallable,
    command: list[str],
    *,
    timeout: float,
    missing_error: Exception,
    nonzero_error: Exception,
) -> None:
    try:
        completed = run_command(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
    except FileNotFoundError as error:
        raise missing_error from error
    except subprocess.TimeoutExpired as error:
        raise DockerFpocketTimeoutError("Docker Fpocket preflight command timed out") from error
    if completed.returncode != 0:
        raise nonzero_error


def _ensure_writable_directory(directory: Path) -> None:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".docker_fpocket_preflight.tmp"
        atomic_write_bytes(probe, b"ok")
        probe.unlink(missing_ok=True)
    except ArtifactWriteError as error:
        msg = "Docker Fpocket staging directory is not writable"
        raise DockerFpocketStagingError(msg) from error
    except OSError as error:
        msg = "Docker Fpocket staging directory is not writable"
        raise DockerFpocketStagingError(msg) from error


def _validate_docker_settings(settings: AppSettings) -> None:
    if settings.fpocket.runner_mode != "docker":
        raise DockerFpocketInvalidConfigurationError(
            "DockerFpocketRunner requires fpocket.runner_mode='docker'"
        )
    if not settings.fpocket.docker_image.strip():
        raise DockerFpocketInvalidConfigurationError("docker_image must be non-empty")
    workdir = settings.fpocket.docker_work_directory
    if not workdir.startswith("/") or "\\" in workdir:
        raise DockerFpocketInvalidConfigurationError(
            "docker_work_directory must be an absolute Linux path"
        )


def _safe_staged_filename(filename: str) -> str:
    candidate = SAFE_FILENAME_PATTERN.sub("_", Path(filename).name)
    if not candidate or candidate in {".", ".."}:
        return "input.pdb"
    return candidate


def _safe_executable_label(executable_path: Path) -> str:
    if executable_path.is_absolute():
        return executable_path.name
    return str(executable_path)


def _stored_docker_command(command: Sequence[str]) -> list[str]:
    if not command:
        return []
    return [_safe_executable_label(Path(command[0])), *command[1:]]
