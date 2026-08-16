"""Geometry-only Fpocket export for publication case studies.

This layer runs or consumes the production Fpocket runner output and exports
publication-facing cavity candidate tables. It is intentionally evidence-blind:
literature evidence, residue mapping, known ligands, and validation references
are not loaded or consulted.
"""

from __future__ import annotations

import csv
import json
import os
import statistics
import tempfile
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import PocketPlatformError
from pocket_platform.fpocket.docker_runner import build_fpocket_runner
from pocket_platform.fpocket.runner import FpocketExecutionResult
from pocket_platform.jobs.manager import JobManager
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate
from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig

CentroidSource = Literal["production", "alpha_sphere_derived", "unavailable"]

CANDIDATE_COLUMNS = [
    "pocket_id",
    "native_fpocket_rank",
    "fpocket_score",
    "druggability_score",
    "volume",
    "alpha_sphere_count",
    "pocket_residue_count",
    "centroid_x",
    "centroid_y",
    "centroid_z",
    "centroid_source",
    "mean_alpha_sphere_radius",
    "alpha_sphere_density",
    "apolar_alpha_sphere_proportion",
    "polarity_score",
    "hydrophobicity_score",
    "charge_score",
    "alpha_sphere_file",
]
POCKET_RESIDUE_COLUMNS = [
    "pocket_id",
    "chain",
    "residue_name",
    "residue_number",
    "insertion_code",
    "normalized_structure_residue_identifier",
]


class FpocketPublicationRunner(Protocol):
    """Subset shared by real and fixture Fpocket runners."""

    def run(self, *, job_id: str, structure_artifact: FileArtifact) -> FpocketExecutionResult:
        """Run or provide one Fpocket execution result."""


class CaseStudyFpocketExportError(RuntimeError):
    """Raised when isolated case-study Fpocket export cannot run technically."""


class PocketResidueExport(BaseModel):
    """Residue identity reported by a geometry-derived Fpocket pocket."""

    chain_id: str | None = None
    residue_name: str
    residue_number: int
    insertion_code: str | None = None
    normalized_structure_residue_identifier: str


class PublicationFpocketCandidate(BaseModel):
    """Publication-facing geometry-derived candidate cavity."""

    pocket_id: str
    native_fpocket_rank: int = Field(ge=1)
    fpocket_score: float | None = None
    druggability_score: float | None = None
    volume: float | None = None
    alpha_sphere_count: int | None = None
    pocket_residue_count: int = Field(ge=0)
    pocket_residues: list[PocketResidueExport] = Field(default_factory=list)
    centroid: AtomCoordinate | None = None
    centroid_source: CentroidSource
    polarity_score: float | None = None
    hydrophobicity_score: float | None = None
    charge_score: float | None = None
    alpha_sphere_density: float | None = None
    mean_alpha_sphere_radius: float | None = None
    apolar_alpha_sphere_proportion: float | None = None
    descriptor_missing_reasons: dict[str, str] = Field(default_factory=dict)
    alpha_sphere_file: str | None = None
    source_files: list[str] = Field(default_factory=list)


class FpocketPublicationSummary(BaseModel):
    """Descriptive statistics for geometry-derived Fpocket candidates."""

    target_id: str
    requested_pdb: str
    generated_at: str
    fpocket_execution_success: bool
    total_pockets_detected: int = Field(ge=0)
    total_pockets_parsed_successfully: int = Field(ge=0)
    total_parsing_failures: int = Field(ge=0)
    highest_native_fpocket_score: float | None = None
    highest_druggability_score: float | None = None
    pocket_with_largest_volume: str | None = None
    median_pocket_volume: float | None = None
    median_pocket_residue_count: float | None = None
    total_alpha_spheres_across_all_candidates: int = Field(ge=0)
    structure_checksum_sha256: str | None = None
    fpocket_version: str | None = None
    execution_command: list[str] = Field(default_factory=list)
    execution_configuration: dict[str, str | float | list[str]] = Field(default_factory=dict)
    fpocket_provenance: str
    duration_seconds: float | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class FpocketPublicationRunResult(BaseModel):
    """Complete isolated Fpocket publication export result."""

    case_study_root: Path
    fpocket_root: Path
    candidates: list[PublicationFpocketCandidate]
    summary: FpocketPublicationSummary


def run_case_study_fpocket_export(
    *,
    config_path: Path,
    settings: AppSettings | None = None,
    fpocket_runner: FpocketPublicationRunner | None = None,
    generated_at: str | None = None,
    overwrite: bool = False,
) -> FpocketPublicationRunResult:
    """Run geometry-only Fpocket export for an isolated publication case study."""

    config = _load_config(config_path)
    case_root = config_path.parent
    fpocket_root = case_root / "fpocket"
    alpha_root = fpocket_root / "alpha_spheres"
    _prepare_fpocket_root(fpocket_root, alpha_root, overwrite)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    resolved_settings = settings or AppSettings()
    structure_path = case_root / config.structure_path
    job_manager = JobManager(resolved_settings)
    workspace = job_manager.create_job()

    if not structure_path.exists():
        summary = _failure_summary(
            config=config,
            generated_at=timestamp,
            settings=resolved_settings,
            error="structure_missing",
        )
        _write_outputs(fpocket_root, alpha_root, [], summary)
        return FpocketPublicationRunResult(
            case_study_root=case_root,
            fpocket_root=fpocket_root,
            candidates=[],
            summary=summary,
        )

    structure_bytes = structure_path.read_bytes()
    structure_artifact = job_manager.save_input_file(
        workspace.job_id,
        structure_path.name,
        structure_bytes,
        provenance=f"publication case-study Fpocket input {config.case_study_id}",
        artifact_id=f"publication:{config.case_study_id}:fpocket_input_structure",
    )
    runner = fpocket_runner or build_fpocket_runner(resolved_settings, job_manager)
    try:
        execution = runner.run(job_id=workspace.job_id, structure_artifact=structure_artifact)
    except PocketPlatformError as error:
        summary = _failure_summary(
            config=config,
            generated_at=timestamp,
            settings=resolved_settings,
            error=type(error).__name__,
            structure_checksum=_sha256(structure_bytes),
        )
        _write_outputs(fpocket_root, alpha_root, [], summary)
        return FpocketPublicationRunResult(
            case_study_root=case_root,
            fpocket_root=fpocket_root,
            candidates=[],
            summary=summary,
        )

    candidates = _publication_candidates(
        execution.run_result.candidates,
        alpha_root=alpha_root,
        case_root=case_root,
    )
    summary = _summary(
        config=config,
        generated_at=timestamp,
        settings=resolved_settings,
        execution=execution,
        candidates=candidates,
        structure_checksum=_sha256(structure_bytes),
    )
    _write_outputs(fpocket_root, alpha_root, candidates, summary)
    return FpocketPublicationRunResult(
        case_study_root=case_root,
        fpocket_root=fpocket_root,
        candidates=candidates,
        summary=summary,
    )


def _publication_candidates(
    candidates: list[FpocketCandidate],
    *,
    alpha_root: Path,
    case_root: Path,
) -> list[PublicationFpocketCandidate]:
    exports: list[PublicationFpocketCandidate] = []
    for rank, candidate in enumerate(
        sorted(candidates, key=lambda item: _candidate_sort_key(item.candidate_id)),
        start=1,
    ):
        alpha_file = alpha_root / f"{candidate.candidate_id}_alpha_spheres.json"
        _write_alpha_spheres(alpha_file, candidate.alpha_spheres)
        centroid, centroid_source = _centroid(candidate.alpha_spheres)
        descriptors = candidate.descriptors
        exports.append(
            PublicationFpocketCandidate(
                pocket_id=candidate.candidate_id,
                native_fpocket_rank=rank,
                fpocket_score=descriptors.score,
                druggability_score=descriptors.druggability_score,
                volume=descriptors.volume,
                alpha_sphere_count=descriptors.alpha_sphere_count,
                pocket_residue_count=len(candidate.residues),
                pocket_residues=[_residue_export(residue) for residue in candidate.residues],
                centroid=centroid,
                centroid_source=centroid_source,
                alpha_sphere_density=_alpha_sphere_density(candidate),
                mean_alpha_sphere_radius=descriptors.mean_alpha_sphere_radius,
                descriptor_missing_reasons=descriptors.missing_descriptor_reasons,
                alpha_sphere_file=_relative_case_path(alpha_file, case_root),
                source_files=_source_file_paths(candidate),
            )
        )
    return exports


def _summary(
    *,
    config: PublicationCaseStudyConfig,
    generated_at: str,
    settings: AppSettings,
    execution: FpocketExecutionResult,
    candidates: list[PublicationFpocketCandidate],
    structure_checksum: str,
) -> FpocketPublicationSummary:
    volumes = [candidate.volume for candidate in candidates if candidate.volume is not None]
    residue_counts = [candidate.pocket_residue_count for candidate in candidates]
    largest = max(
        (candidate for candidate in candidates if candidate.volume is not None),
        key=lambda item: item.volume or 0.0,
        default=None,
    )
    return FpocketPublicationSummary(
        target_id=config.case_study_id,
        requested_pdb=config.requested_pdb,
        generated_at=generated_at,
        fpocket_execution_success=True,
        total_pockets_detected=len(candidates),
        total_pockets_parsed_successfully=len(candidates),
        total_parsing_failures=0,
        highest_native_fpocket_score=_max_optional(
            candidate.fpocket_score for candidate in candidates
        ),
        highest_druggability_score=_max_optional(
            candidate.druggability_score for candidate in candidates
        ),
        pocket_with_largest_volume=largest.pocket_id if largest else None,
        median_pocket_volume=statistics.median(volumes) if volumes else None,
        median_pocket_residue_count=(
            statistics.median(residue_counts) if residue_counts else None
        ),
        total_alpha_spheres_across_all_candidates=sum(
            candidate.alpha_sphere_count or 0 for candidate in candidates
        ),
        structure_checksum_sha256=structure_checksum,
        fpocket_version=None,
        execution_command=_safe_execution_command(execution.run_result.command),
        execution_configuration=_execution_configuration(settings),
        fpocket_provenance=_fpocket_provenance(settings),
        duration_seconds=execution.duration_seconds,
        warnings=[warning.code for warning in execution.parse_result.warnings],
        errors=[],
    )


def _failure_summary(
    *,
    config: PublicationCaseStudyConfig,
    generated_at: str,
    settings: AppSettings,
    error: str,
    structure_checksum: str | None = None,
) -> FpocketPublicationSummary:
    return FpocketPublicationSummary(
        target_id=config.case_study_id,
        requested_pdb=config.requested_pdb,
        generated_at=generated_at,
        fpocket_execution_success=False,
        total_pockets_detected=0,
        total_pockets_parsed_successfully=0,
        total_parsing_failures=1,
        total_alpha_spheres_across_all_candidates=0,
        structure_checksum_sha256=structure_checksum,
        execution_configuration=_execution_configuration(settings),
        fpocket_provenance=_fpocket_provenance(settings),
        errors=[error],
    )


def _write_outputs(
    fpocket_root: Path,
    alpha_root: Path,
    candidates: list[PublicationFpocketCandidate],
    summary: FpocketPublicationSummary,
) -> None:
    _write_json(fpocket_root / "fpocket_candidates.json", {"candidates": candidates})
    _write_candidates_csv(fpocket_root / "fpocket_candidates.csv", candidates)
    _write_json(fpocket_root / "fpocket_summary.json", summary)
    _write_pocket_residues_csv(fpocket_root / "pocket_residues.csv", candidates)
    alpha_root.mkdir(parents=True, exist_ok=True)


def _write_alpha_spheres(path: Path, alpha_spheres: list[AlphaSphere]) -> None:
    payload = {
        "alpha_spheres": [
            {
                "sphere_id": sphere.sphere_id,
                "x": sphere.center.x,
                "y": sphere.center.y,
                "z": sphere.center.z,
                "radius_angstrom": sphere.radius_angstrom,
            }
            for sphere in alpha_spheres
        ]
    }
    _write_json(path, payload)


def _write_candidates_csv(
    path: Path,
    candidates: list[PublicationFpocketCandidate],
) -> None:
    rows = [
        {
            "pocket_id": candidate.pocket_id,
            "native_fpocket_rank": candidate.native_fpocket_rank,
            "fpocket_score": _csv_optional(candidate.fpocket_score),
            "druggability_score": _csv_optional(candidate.druggability_score),
            "volume": _csv_optional(candidate.volume),
            "alpha_sphere_count": _csv_optional(candidate.alpha_sphere_count),
            "pocket_residue_count": candidate.pocket_residue_count,
            "centroid_x": _csv_optional(candidate.centroid.x if candidate.centroid else None),
            "centroid_y": _csv_optional(candidate.centroid.y if candidate.centroid else None),
            "centroid_z": _csv_optional(candidate.centroid.z if candidate.centroid else None),
            "centroid_source": candidate.centroid_source,
            "mean_alpha_sphere_radius": _csv_optional(candidate.mean_alpha_sphere_radius),
            "alpha_sphere_density": _csv_optional(candidate.alpha_sphere_density),
            "apolar_alpha_sphere_proportion": _csv_optional(
                candidate.apolar_alpha_sphere_proportion
            ),
            "polarity_score": _csv_optional(candidate.polarity_score),
            "hydrophobicity_score": _csv_optional(candidate.hydrophobicity_score),
            "charge_score": _csv_optional(candidate.charge_score),
            "alpha_sphere_file": candidate.alpha_sphere_file or "",
        }
        for candidate in candidates
    ]
    _write_csv(path, CANDIDATE_COLUMNS, rows)


def _write_pocket_residues_csv(
    path: Path,
    candidates: list[PublicationFpocketCandidate],
) -> None:
    rows = [
        {
            "pocket_id": candidate.pocket_id,
            "chain": residue.chain_id or "",
            "residue_name": residue.residue_name,
            "residue_number": residue.residue_number,
            "insertion_code": residue.insertion_code or "",
            "normalized_structure_residue_identifier": (
                residue.normalized_structure_residue_identifier
            ),
        }
        for candidate in candidates
        for residue in candidate.pocket_residues
    ]
    _write_csv(path, POCKET_RESIDUE_COLUMNS, rows)


def _residue_export(residue: ResidueIdentity) -> PocketResidueExport:
    return PocketResidueExport(
        chain_id=residue.chain_id,
        residue_name=residue.residue_name,
        residue_number=residue.residue_number,
        insertion_code=residue.insertion_code,
        normalized_structure_residue_identifier=(
            f"{residue.chain_id or ''}:{residue.residue_name}:"
            f"{residue.residue_number}{residue.insertion_code or ''}"
        ),
    )


def _centroid(alpha_spheres: list[AlphaSphere]) -> tuple[AtomCoordinate | None, CentroidSource]:
    if not alpha_spheres:
        return None, "unavailable"
    count = len(alpha_spheres)
    return (
        AtomCoordinate(
            x=sum(sphere.center.x for sphere in alpha_spheres) / count,
            y=sum(sphere.center.y for sphere in alpha_spheres) / count,
            z=sum(sphere.center.z for sphere in alpha_spheres) / count,
            element=None,
            atom_name="centroid",
        ),
        "alpha_sphere_derived",
    )


def _alpha_sphere_density(candidate: FpocketCandidate) -> float | None:
    volume = candidate.descriptors.volume
    count = candidate.descriptors.alpha_sphere_count
    if volume is None or volume <= 0 or count is None:
        return None
    return count / volume


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        msg = f"could not load case-study config: {path}"
        raise CaseStudyFpocketExportError(msg) from error


def _prepare_fpocket_root(fpocket_root: Path, alpha_root: Path, overwrite: bool) -> None:
    paths = [
        fpocket_root / "fpocket_candidates.json",
        fpocket_root / "fpocket_candidates.csv",
        fpocket_root / "fpocket_summary.json",
        fpocket_root / "pocket_residues.csv",
    ]
    existing = [path for path in paths if path.exists()]
    if existing and not overwrite:
        raise CaseStudyFpocketExportError("Fpocket publication outputs already exist")
    if overwrite:
        for path in existing:
            path.unlink()
        if alpha_root.exists():
            for path in alpha_root.glob("*"):
                if path.is_file():
                    path.unlink()
    alpha_root.mkdir(parents=True, exist_ok=True)
    fpocket_root.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, payload: BaseModel | dict[str, Any]) -> None:
    if isinstance(payload, BaseModel):
        data = payload.model_dump(mode="json")
    else:
        data = {
            key: [
                item.model_dump(mode="json") if isinstance(item, BaseModel) else item
                for item in value
            ]
            if isinstance(value, list)
            else value
            for key, value in payload.items()
        }
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if _looks_absolute(text):
        raise CaseStudyFpocketExportError("refusing to write absolute paths")
    _atomic_write_text(path, text)


def _write_csv(path: Path, fieldnames: list[str], rows: Sequence[Mapping[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        text = temporary_path.read_text(encoding="utf-8")
        if _looks_absolute(text):
            raise CaseStudyFpocketExportError("refusing to write absolute paths")
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _execution_configuration(settings: AppSettings) -> dict[str, str | float | list[str]]:
    return {
        "runner_mode": settings.fpocket.runner_mode,
        "docker_image": settings.fpocket.docker_image,
        "timeout_seconds": settings.fpocket.timeout_seconds,
        "extra_arguments": list(settings.fpocket.extra_arguments),
    }


def _fpocket_provenance(settings: AppSettings) -> str:
    if settings.fpocket.runner_mode == "docker":
        return f"docker:{settings.fpocket.docker_image}"
    return f"native:{settings.fpocket.executable_path.name}"


def _source_file_paths(candidate: FpocketCandidate) -> list[str]:
    paths = [
        _safe_artifact_path(artifact.path)
        for artifact in [candidate.pocket_atom_file, *candidate.source_files]
    ]
    return sorted(dict.fromkeys(paths))


def _safe_execution_command(command: list[str]) -> list[str]:
    return [_safe_command_part(part) for part in command]


def _safe_command_part(part: str) -> str:
    if _looks_absolute(part):
        path = Path(part)
        return f"<absolute-path>/{path.name}" if path.name else "<absolute-path>"
    return part.replace("\\", "/")


def _safe_artifact_path(path: Path) -> str:
    if path.is_absolute():
        return f"fpocket_runner_artifact/{path.name}"
    return path.as_posix()


def _relative_case_path(path: Path, case_root: Path) -> str:
    return path.relative_to(case_root).as_posix()


def _max_optional(values: Any) -> float | None:
    realized = [value for value in values if value is not None]
    return max(realized) if realized else None


def _candidate_sort_key(candidate_id: str) -> tuple[int, str]:
    if candidate_id.startswith("pocket"):
        try:
            return (int(candidate_id.removeprefix("pocket")), candidate_id)
        except ValueError:
            pass
    return (10**9, candidate_id)


def _csv_optional(value: object | None) -> object:
    return "" if value is None else value


def _sha256(content: bytes) -> str:
    import hashlib

    return hashlib.sha256(content).hexdigest()


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
