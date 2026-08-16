"""Publication docking-grid export for isolated case-study pockets.

This layer consumes the Step 9 selected pocket and fixed Fpocket alpha-sphere
artifacts, then delegates grid construction to the production grid generator.
It does not rerank pockets, rerun Fpocket, alter matching, or consult
retrospective ligand validation metadata.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.config import AppSettings
from pocket_platform.grid.exporter import export_grid_csv, export_grid_pdb
from pocket_platform.grid.generator import GridGenerationAudit, generate_pocket_grid
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact
from pocket_platform.schemas.fpocket import AlphaSphere
from pocket_platform.schemas.grid import GridGenerationResult, GridPoint, SelectedPocketReference
from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig
from pocket_platform.validation.case_study_fpocket import PublicationFpocketCandidate
from pocket_platform.validation.case_study_matching import EvidenceGeometryMetric
from pocket_platform.validation.case_study_ranking import RankingSummary

ScoreLabel = Literal["score_not_probability"]

class CaseStudyGridError(RuntimeError):
    """Raised when isolated publication grid generation cannot run."""


class CoordinateTriple(BaseModel):
    """Simple 3D coordinate/dimension record in angstrom units."""

    x: float
    y: float
    z: float


class DockingBoxExport(BaseModel):
    """Software-neutral docking box derived from final grid coordinates."""

    center_x: float
    center_y: float
    center_z: float
    size_x: float
    size_y: float
    size_z: float
    units: str = "angstrom"
    derivation: str = "final_grid_coordinate_extents"


class CaseStudyGridSummary(BaseModel):
    """Publication-facing grid-generation summary."""

    target_id: str
    requested_pdb: str
    generated_at: str
    selected_pocket_id: str
    selected_pocket_kind: Literal["unmerged", "merged"]
    source_selection_step: Literal["production_ranking_step9"] = "production_ranking_step9"
    selected_pocket_production_ranking_score: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
    )
    ranking_score_label: ScoreLabel = "score_not_probability"
    grid_center: CoordinateTriple | None = None
    grid_minimum: CoordinateTriple | None = None
    grid_maximum: CoordinateTriple | None = None
    grid_dimensions: CoordinateTriple | None = None
    grid_spacing: float = Field(gt=0.0)
    raw_grid_point_count: int = Field(ge=0)
    retained_grid_point_count: int = Field(ge=0)
    final_grid_point_count: int = Field(ge=0)
    grid_construction_method: str
    source_alpha_sphere_count: int = Field(ge=0)
    source_pocket_residue_count: int = Field(ge=0)
    pocket_merging_status: str
    selected_pocket_evidence_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    selected_pocket_precision: float | None = Field(default=None, ge=0.0, le=1.0)
    selected_pocket_jaccard: float | None = Field(default=None, ge=0.0, le=1.0)
    evidence_metrics_source: str
    docking_box_available: bool
    generation_warnings: list[str] = Field(default_factory=list)
    output_files: dict[str, str] = Field(default_factory=dict)


class CaseStudyGridRunResult(BaseModel):
    """Complete isolated publication grid result."""

    case_study_root: Path
    grid_root: Path
    grid: GridGenerationResult
    audit: GridGenerationAudit
    summary: CaseStudyGridSummary
    docking_box: DockingBoxExport | None = None


def run_case_study_grid_generation(
    *,
    config_path: Path,
    settings: AppSettings | None = None,
    generated_at: str | None = None,
    overwrite: bool = False,
) -> CaseStudyGridRunResult:
    """Generate a docking-ready grid for the Step 9 selected pocket."""

    config = _load_config(config_path)
    case_root = config_path.parent
    grid_root = case_root / "grid"
    _prepare_grid_root(grid_root, overwrite)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    resolved_settings = settings or AppSettings()
    ranking = _load_ranking_summary(case_root)
    selected_id = ranking.selected_pocket_id
    if not selected_id:
        raise CaseStudyGridError("Step 9 ranking_summary.json has no selected pocket")
    candidates = _load_candidates(case_root)
    selected = candidates.get(selected_id)
    if selected is None:
        raise CaseStudyGridError(f"selected pocket missing from Fpocket candidates: {selected_id}")
    alpha_spheres = _load_alpha_spheres(case_root, selected)
    source = SelectedPocketReference(
        kind=ranking.selected_pocket_kind or "unmerged",
        selected_result_id=selected_id,
        source_component_ids=[selected_id],
        chain_ids=sorted({residue.chain_id or "" for residue in selected.pocket_residues}),
        source_files=[
            FileArtifact(
                path=Path(selected.alpha_sphere_file or ""),
                artifact_type="fpocket_alpha_spheres",
                provenance="publication case-study selected pocket alpha spheres",
                artifact_id=f"publication:{selected_id}:alpha_spheres",
            )
        ]
        if selected.alpha_sphere_file
        else [],
        provenance="production_ranking_step9",
    )
    audit = generate_pocket_grid(
        grid_id=f"{config.case_study_id}_{selected_id}_grid",
        source_pocket=source,
        alpha_spheres=alpha_spheres,
        pocket_heavy_atoms=[],
        protein_heavy_atoms=[],
        settings=resolved_settings.grid,
    )
    metric = _load_selected_metric(case_root, selected_id)
    docking_box = _docking_box(audit.result.points)
    summary = _summary(
        config=config,
        ranking=ranking,
        selected=selected,
        audit=audit,
        metric=metric,
        generated_at=timestamp,
        docking_box=docking_box,
    )
    _write_outputs(case_root, grid_root, audit.result, summary, docking_box)
    return CaseStudyGridRunResult(
        case_study_root=case_root,
        grid_root=grid_root,
        grid=audit.result,
        audit=audit,
        summary=summary,
        docking_box=docking_box,
    )


def _summary(
    *,
    config: PublicationCaseStudyConfig,
    ranking: RankingSummary,
    selected: PublicationFpocketCandidate,
    audit: GridGenerationAudit,
    metric: EvidenceGeometryMetric | None,
    generated_at: str,
    docking_box: DockingBoxExport | None,
) -> CaseStudyGridSummary:
    extents = _grid_extents(audit.result.points)
    return CaseStudyGridSummary(
        target_id=config.case_study_id,
        requested_pdb=config.requested_pdb,
        generated_at=generated_at,
        selected_pocket_id=selected.pocket_id,
        selected_pocket_kind=ranking.selected_pocket_kind or "unmerged",
        selected_pocket_production_ranking_score=ranking.selected_ranking_score,
        ranking_score_label=ranking.ranking_score_label,
        grid_center=extents["center"],
        grid_minimum=extents["minimum"],
        grid_maximum=extents["maximum"],
        grid_dimensions=extents["dimensions"],
        grid_spacing=audit.result.specification.spacing_angstrom,
        raw_grid_point_count=audit.raw_grid_point_count,
        retained_grid_point_count=audit.final_point_count,
        final_grid_point_count=audit.final_point_count,
        grid_construction_method=(
            "production_alpha_sphere_grid_with_configured_hull_and_steric_filters"
        ),
        source_alpha_sphere_count=selected.alpha_sphere_count or len(audit.result.points),
        source_pocket_residue_count=selected.pocket_residue_count,
        pocket_merging_status="unmerged_selected_pocket",
        selected_pocket_evidence_recall=metric.recall if metric else None,
        selected_pocket_precision=metric.precision if metric else None,
        selected_pocket_jaccard=metric.jaccard if metric else None,
        evidence_metrics_source="inherited_from_step8_not_recomputed",
        docking_box_available=docking_box is not None,
        generation_warnings=[warning.code for warning in audit.warnings],
        output_files={
            "grid_summary": "grid/grid_summary.json",
            "grid_points_json": "grid/grid_points.json",
            "grid_points_csv": "grid/grid_points.csv",
            "grid_points_pdb": "grid/grid_points.pdb",
            "docking_box": "grid/docking_box.json",
            "docking_site_notes": "grid/docking_site_notes.md",
        },
    )


def _write_outputs(
    case_root: Path,
    grid_root: Path,
    grid: GridGenerationResult,
    summary: CaseStudyGridSummary,
    docking_box: DockingBoxExport | None,
) -> None:
    _write_json(grid_root / "grid_summary.json", summary)
    _write_json(grid_root / "grid_points.json", {"grid_points": _grid_points_payload(grid.points)})
    export_grid_csv(job_directory=case_root, grid=grid, filename="grid_points.csv")
    export_grid_pdb(job_directory=case_root, grid=grid, filename="grid_points.pdb")
    if docking_box is not None:
        _write_json(grid_root / "docking_box.json", docking_box)
    else:
        _write_json(grid_root / "docking_box.json", {"available": False, "reason": "empty_grid"})
    _write_notes(grid_root / "docking_site_notes.md", summary)


def _load_ranking_summary(case_root: Path) -> RankingSummary:
    path = case_root / "ranking" / "ranking_summary.json"
    try:
        return RankingSummary.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        raise CaseStudyGridError("could not load ranking_summary.json") from error


def _load_candidates(case_root: Path) -> dict[str, PublicationFpocketCandidate]:
    path = case_root / "fpocket" / "fpocket_candidates.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyGridError("could not load fpocket_candidates.json") from error
    raw = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyGridError("fpocket_candidates.json must contain candidates")
    candidates = [PublicationFpocketCandidate.model_validate(item) for item in raw]
    return {candidate.pocket_id: candidate for candidate in candidates}


def _load_selected_metric(case_root: Path, pocket_id: str) -> EvidenceGeometryMetric | None:
    path = case_root / "matching" / "evidence_geometry_metrics.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyGridError("could not load evidence_geometry_metrics.json") from error
    raw = payload.get("metrics") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyGridError("evidence_geometry_metrics.json must contain metrics")
    metrics = [EvidenceGeometryMetric.model_validate(item) for item in raw]
    return next((metric for metric in metrics if metric.pocket_id == pocket_id), None)


def _load_alpha_spheres(
    case_root: Path,
    selected: PublicationFpocketCandidate,
) -> list[AlphaSphere]:
    if not selected.alpha_sphere_file:
        raise CaseStudyGridError("selected pocket has no alpha_sphere_file")
    path = case_root / selected.alpha_sphere_file
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyGridError("could not load selected alpha spheres") from error
    raw = payload.get("alpha_spheres") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyGridError("alpha-sphere artifact must contain alpha_spheres")
    spheres = [
        AlphaSphere(
            sphere_id=str(item["sphere_id"]),
            center=AtomCoordinate(
                x=float(item["x"]),
                y=float(item["y"]),
                z=float(item["z"]),
                atom_name="AS",
            ),
            radius_angstrom=float(item["radius_angstrom"]),
        )
        for item in raw
        if isinstance(item, dict)
    ]
    if not spheres:
        raise CaseStudyGridError("selected pocket has no alpha spheres")
    return spheres


def _grid_points_payload(points: list[GridPoint]) -> list[dict[str, float | int | str]]:
    return [
        {
            "index": index,
            "x": point.coordinate.x,
            "y": point.coordinate.y,
            "z": point.coordinate.z,
            "source_alpha_sphere_id": point.source_alpha_sphere_id or "",
        }
        for index, point in enumerate(
            sorted(
                points,
                key=lambda item: (item.coordinate.x, item.coordinate.y, item.coordinate.z),
            ),
            start=1,
        )
    ]


def _docking_box(points: list[GridPoint]) -> DockingBoxExport | None:
    extents = _grid_extents(points)
    center = extents["center"]
    dimensions = extents["dimensions"]
    if center is None or dimensions is None:
        return None
    return DockingBoxExport(
        center_x=center.x,
        center_y=center.y,
        center_z=center.z,
        size_x=dimensions.x,
        size_y=dimensions.y,
        size_z=dimensions.z,
    )


def _grid_extents(points: list[GridPoint]) -> dict[str, CoordinateTriple | None]:
    if not points:
        return {"minimum": None, "maximum": None, "center": None, "dimensions": None}
    xs = [point.coordinate.x for point in points]
    ys = [point.coordinate.y for point in points]
    zs = [point.coordinate.z for point in points]
    minimum = CoordinateTriple(x=min(xs), y=min(ys), z=min(zs))
    maximum = CoordinateTriple(x=max(xs), y=max(ys), z=max(zs))
    dimensions = CoordinateTriple(
        x=maximum.x - minimum.x,
        y=maximum.y - minimum.y,
        z=maximum.z - minimum.z,
    )
    center = CoordinateTriple(
        x=(minimum.x + maximum.x) / 2,
        y=(minimum.y + maximum.y) / 2,
        z=(minimum.z + maximum.z) / 2,
    )
    return {
        "minimum": minimum,
        "maximum": maximum,
        "center": center,
        "dimensions": dimensions,
    }


def _write_notes(path: Path, summary: CaseStudyGridSummary) -> None:
    center = _triple(summary.grid_center)
    dimensions = _triple(summary.grid_dimensions)
    text = "\n".join(
        [
            f"# {summary.target_id} Docking Site Notes",
            "",
            f"- Selected pocket: {summary.selected_pocket_id}",
            f"- Selection source: {summary.source_selection_step}",
            f"- Grid center (angstrom): {center}",
            f"- Grid dimensions (angstrom): {dimensions}",
            f"- Grid spacing (angstrom): {summary.grid_spacing:g}",
            f"- Final grid point count: {summary.final_grid_point_count}",
            f"- Source structure: {summary.requested_pdb}",
            "- Coordinate units: angstrom",
            "- Retrospective ligand coordinates were not used to generate this grid.",
            "- Ranking scores are scores, not probabilities.",
            "",
        ]
    )
    if _looks_absolute(text):
        raise CaseStudyGridError("refusing to write absolute paths")
    _atomic_write_text(path, text)


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        msg = f"could not load case-study config: {path}"
        raise CaseStudyGridError(msg) from error


def _prepare_grid_root(grid_root: Path, overwrite: bool) -> None:
    paths = [
        grid_root / "grid_summary.json",
        grid_root / "grid_points.json",
        grid_root / "grid_points.csv",
        grid_root / "grid_points.pdb",
        grid_root / "docking_box.json",
        grid_root / "docking_site_notes.md",
    ]
    existing = [path for path in paths if path.exists()]
    if existing and not overwrite:
        raise CaseStudyGridError("grid outputs already exist")
    if overwrite:
        for path in existing:
            path.unlink()
        manifest = grid_root.parent / "report" / "artifact_manifest.json"
        if manifest.exists():
            manifest.unlink()
    grid_root.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, payload: BaseModel | dict[str, Any]) -> None:
    data = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if _looks_absolute(text):
        raise CaseStudyGridError("refusing to write absolute paths")
    _atomic_write_text(path, text)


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


def _triple(value: CoordinateTriple | None) -> str:
    if value is None:
        return "unavailable"
    return f"{value.x:.3f}, {value.y:.3f}, {value.z:.3f}"


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
