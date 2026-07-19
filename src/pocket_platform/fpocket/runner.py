"""Subprocess runner for local Fpocket execution."""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import BaseModel

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import (
    FpocketExecutableUnavailableError,
    FpocketInvalidInputError,
    FpocketMissingOutputError,
    FpocketNonZeroExitError,
    FpocketTimeoutError,
)
from pocket_platform.fpocket.parser import FpocketParseResult, parse_fpocket_output
from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
    sha256_bytes,
)
from pocket_platform.jobs.manager import JobManager
from pocket_platform.schemas.common import FileArtifact
from pocket_platform.schemas.fpocket import FpocketRunResult


class FpocketExecutionResult(BaseModel):
    """Fpocket process result plus parsed geometric candidates."""

    run_result: FpocketRunResult
    parse_result: FpocketParseResult
    duration_seconds: float


RunCallable = Callable[..., subprocess.CompletedProcess[str]]


class FpocketRunner:
    """Run Fpocket on a manifest-backed PDB artifact and parse its raw output."""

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

    def run(self, *, job_id: str, structure_artifact: FileArtifact) -> FpocketExecutionResult:
        """Execute Fpocket and return parsed candidates without downstream matching."""

        workspace = self.job_manager.require_job(job_id)
        manifest_artifact = _resolve_manifest_artifact(
            self.job_manager.load_artifact_manifest(job_id),
            structure_artifact,
        )
        if manifest_artifact.artifact_type != "pdb":
            raise FpocketInvalidInputError("Fpocket runner accepts only validated PDB artifacts")
        source_path = _resolve_artifact_path(workspace.job_directory, manifest_artifact)
        output_directory = workspace.directories["fpocket"] / f"{source_path.stem}_out"
        actual_command = [
            str(self.settings.fpocket.executable_path),
            "-f",
            str(source_path),
            *self.settings.fpocket.extra_arguments,
        ]
        stored_command = [
            _safe_executable_label(self.settings.fpocket.executable_path),
            "-f",
            str(manifest_artifact.path),
            *self.settings.fpocket.extra_arguments,
        ]
        start = time.perf_counter()
        try:
            completed = self._run_command(
                actual_command,
                cwd=workspace.directories["fpocket"],
                capture_output=True,
                text=True,
                timeout=self.settings.fpocket.timeout_seconds,
                shell=False,
            )
        except FileNotFoundError as error:
            raise FpocketExecutableUnavailableError("Fpocket executable is unavailable") from error
        except subprocess.TimeoutExpired as error:
            raise FpocketTimeoutError("Fpocket execution timed out") from error
        duration = time.perf_counter() - start
        stdout_artifact = _write_text_artifact(
            job_directory=workspace.job_directory,
            path=workspace.directories["fpocket"] / "fpocket_stdout.txt",
            text=completed.stdout or "",
            artifact_type="fpocket_stdout",
            artifact_id="fpocket:stdout",
            provenance="Fpocket stdout",
        )
        stderr_artifact = _write_text_artifact(
            job_directory=workspace.job_directory,
            path=workspace.directories["fpocket"] / "fpocket_stderr.txt",
            text=completed.stderr or "",
            artifact_type="fpocket_stderr",
            artifact_id="fpocket:stderr",
            provenance="Fpocket stderr",
        )
        if completed.returncode != 0:
            raise FpocketNonZeroExitError(f"Fpocket exited with return code {completed.returncode}")
        if not output_directory.exists():
            raise FpocketMissingOutputError("Fpocket did not produce the expected output directory")
        output_artifact = create_file_artifact(
            job_directory=workspace.job_directory,
            saved_path=output_directory,
            artifact_type="fpocket_output_directory",
            provenance="Fpocket raw output directory",
            artifact_id="fpocket:output_directory",
            generated_by="pocket_platform.fpocket",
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


def _resolve_artifact_path(job_directory: Path, artifact: FileArtifact) -> Path:
    if artifact.path.is_absolute():
        raise FpocketInvalidInputError("Fpocket structure artifact path must be job-relative")
    candidate = (job_directory / artifact.path).resolve()
    root = job_directory.resolve()
    try:
        candidate.relative_to(root)
    except ValueError as error:
        raise FpocketInvalidInputError("Fpocket artifact path escapes the job directory") from error
    if not candidate.exists():
        raise FpocketInvalidInputError(f"Fpocket input artifact file is missing: {artifact.path}")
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
        generated_by="pocket_platform.fpocket",
    )
    add_artifact_to_manifest(job_directory, artifact)
    return artifact


def _safe_executable_label(executable_path: Path) -> str:
    if executable_path.is_absolute():
        return executable_path.name
    return str(executable_path)


def command_contains_absolute_path(command: Sequence[str]) -> bool:
    """Return whether a user-facing command accidentally exposes an absolute path."""

    return any(Path(part).is_absolute() for part in command)
