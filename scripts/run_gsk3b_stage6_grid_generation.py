"""Run Stage 6 GSK3B ranked-pocket grid-generation validation."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from time import perf_counter
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pydantic import BaseModel, Field, ValidationError  # noqa: E402

from pocket_platform.config import AppSettings  # noqa: E402
from pocket_platform.exceptions import ArtifactWriteError, PocketPlatformError  # noqa: E402
from pocket_platform.grid.convex_hull import filter_points_by_convex_hull  # noqa: E402
from pocket_platform.grid.generator import (  # noqa: E402
    GridBoundingBox,
    build_bounding_box,
    estimate_grid_point_count,
    filter_points_inside_alpha_spheres,
)
from pocket_platform.grid.steric_filter import filter_steric_clashes  # noqa: E402
from pocket_platform.jobs.artifacts import atomic_write_bytes  # noqa: E402
from pocket_platform.jobs.manager import JobManager  # noqa: E402
from pocket_platform.schemas.common import AtomCoordinate, ResidueIdentity  # noqa: E402
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate  # noqa: E402
from pocket_platform.schemas.grid import GridPoint, SelectedPocketReference  # noqa: E402
from pocket_platform.structure.parser import StructureParser, StructureParseResult  # noqa: E402

DEFAULT_STRUCTURE_PATH = Path("data/validation/gsk3b/input/6AE3.pdb")
DEFAULT_STAGE4_CANDIDATES = Path("data/validation/gsk3b/reports/stage4/fpocket_candidates.json")
DEFAULT_STAGE5_RANKING = Path("data/validation/gsk3b/reports/stage5/ranking.json")
DEFAULT_STAGE5_RANKING_TABLE = Path("data/validation/gsk3b/reports/stage5/ranking_table.csv")
DEFAULT_STAGE5_MERGED = Path("data/validation/gsk3b/reports/stage5/merged_pockets.json")
DEFAULT_REPORT_DIR = Path("data/validation/gsk3b/reports/stage6")
REQUIRED_OUTPUT_NAMES = {
    "selected_ranked_pocket.json",
    "grid_generation_audit.json",
    "docking_box.json",
    "selected_pocket_grid.xyz",
    "selected_pocket_grid.csv",
    "selected_pocket_grid.pdb",
    "vina.conf",
    "gnina_box.txt",
    "stage6_metrics.json",
    "stage6_summary.md",
}


class Stage6ValidationError(PocketPlatformError):
    """Typed Stage 6 validation failure with a stable category."""

    def __init__(self, failure_kind: str, message: str) -> None:
        self.failure_kind = failure_kind
        super().__init__(f"{failure_kind}: {message}")


class RankedPocketAdapter(BaseModel):
    """Frozen Stage 5 ranked result consumed without reranking."""

    result_id: str
    pocket_kind: str
    source_component_ids: list[str] = Field(min_length=1)
    chains_represented: list[str] = Field(default_factory=list)
    ranking_score: float = Field(ge=0.0, le=1.0)
    score_label: str


class SelectedPocketGeometry(BaseModel):
    """Resolved selected geometry used to generate the grid."""

    selected: RankedPocketAdapter
    candidates: list[FpocketCandidate]
    alpha_spheres: list[AlphaSphere]
    pocket_heavy_atoms: list[AtomCoordinate]
    protein_heavy_atoms: list[AtomCoordinate]


class DockingBox(BaseModel):
    """Docking-box metadata derived only from final retained grid points."""

    center_x: float
    center_y: float
    center_z: float
    size_x: float
    size_y: float
    size_z: float
    min_x: float
    min_y: float
    min_z: float
    max_x: float
    max_y: float
    max_z: float
    grid_spacing_angstrom: float
    final_grid_point_count: int = Field(ge=0)


class Stage6Metrics(BaseModel):
    """Top-level Stage 6 validation metrics."""

    technical_execution_passed: bool = False
    scientific_validation_passed: bool = False
    stage_passed: bool = False
    selected_result_id: str | None = None
    merged_status: str | None = None
    source_candidate_ids: list[str] = Field(default_factory=list)
    represented_chains: list[str] = Field(default_factory=list)
    ranking_score: float | None = None
    score_label: str = "score_not_probability"
    equivalent_chain_ambiguity: bool = False
    alpha_sphere_count: int = 0
    pocket_heavy_atom_count: int = 0
    grid_spacing_angstrom: float = 1.5
    estimated_preallocation_grid_count: int = 0
    initial_allocated_point_count: int = 0
    alpha_sphere_retained_count: int = 0
    convex_hull_removed_count: int = 0
    steric_filter_removed_count: int = 0
    final_grid_point_count: int = 0
    initial_bounding_box_dimensions: dict[str, float] = Field(default_factory=dict)
    final_docking_box_center: dict[str, float] | None = None
    final_docking_box_dimensions: dict[str, float] | None = None
    minimum_nearest_protein_atom_distance: float | None = None
    maximum_nearest_protein_atom_distance: float | None = None
    deterministic_output_checksum: str | None = None
    warning_count: int = 0
    warnings: list[str] = Field(default_factory=list)
    failed_checks: list[str] = Field(default_factory=list)
    runtime_seconds_by_substage: dict[str, float] = Field(default_factory=dict)


class Stage6ValidationResult(BaseModel):
    """User-facing Stage 6 validation outputs."""

    stage_passed: bool
    report_directory: Path
    outputs: dict[str, Path] = Field(default_factory=dict)
    metrics: Stage6Metrics


def run_stage6_gsk3b_grid_generation(
    *,
    structure_path: Path = DEFAULT_STRUCTURE_PATH,
    fpocket_candidates_path: Path = DEFAULT_STAGE4_CANDIDATES,
    ranking_path: Path = DEFAULT_STAGE5_RANKING,
    ranking_table_path: Path = DEFAULT_STAGE5_RANKING_TABLE,
    merged_pockets_path: Path = DEFAULT_STAGE5_MERGED,
    report_directory: Path = DEFAULT_REPORT_DIR,
    settings: AppSettings | None = None,
) -> Stage6ValidationResult:
    """Generate a ligand-independent grid for the frozen top-ranked Stage 5 result."""

    resolved_settings = settings or AppSettings()
    _prepare_report_directory(report_directory)
    timings: dict[str, float] = {}
    try:
        ranking = _timed(timings, "load_ranking", lambda: _load_ranking(ranking_path))
        _validate_stage5_support_files(ranking_table_path, merged_pockets_path)
        selected, tied = _select_top_ranked(ranking)
        candidates = _timed(
            timings,
            "load_candidates",
            lambda: _load_candidates(fpocket_candidates_path),
        )
        structure = _timed(
            timings,
            "parse_structure",
            lambda: _parse_structure(structure_path, resolved_settings),
        )
        geometry = _timed(
            timings,
            "resolve_geometry",
            lambda: _resolve_geometry(selected, candidates, structure),
        )
        audit = _timed(
            timings,
            "generate_grid",
            lambda: _generate_grid(geometry, resolved_settings),
        )
        docking_box = _timed(
            timings,
            "docking_box",
            lambda: _docking_box(
                audit["final_points"],
                resolved_settings.grid.grid_spacing_angstrom,
            ),
        )
        nearest = _nearest_protein_distances(
            audit["final_points"],
            geometry.protein_heavy_atoms,
        )
        outputs = _timed(
            timings,
            "export",
            lambda: _write_outputs(
                report_directory=report_directory,
                selected=selected,
                tied=tied,
                geometry=geometry,
                audit=audit,
                docking_box=docking_box,
                nearest_distances=nearest,
                timings=timings,
            ),
        )
        metrics = Stage6Metrics.model_validate_json(
            outputs["stage6_metrics"].read_text(encoding="utf-8")
        )
        return Stage6ValidationResult(
            stage_passed=metrics.stage_passed,
            report_directory=report_directory,
            outputs=outputs,
            metrics=metrics,
        )
    except Stage6ValidationError:
        raise
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as error:
        raise Stage6ValidationError("unexpected_error", str(error)) from error
    except ArtifactWriteError as error:
        raise Stage6ValidationError("export_failure", str(error)) from error


def _load_ranking(path: Path) -> list[RankedPocketAdapter]:
    if not path.exists():
        raise Stage6ValidationError("missing_stage5_ranking", "Stage 5 ranking is missing")
    raw = json.loads(path.read_text(encoding="utf-8"))
    try:
        ranking = [RankedPocketAdapter.model_validate(item) for item in raw]
    except ValidationError as error:
        raise Stage6ValidationError("invalid_stage5_ranking", str(error)) from error
    if not ranking:
        raise Stage6ValidationError("no_ranked_result", "Stage 5 ranking contains no results")
    return ranking


def _validate_stage5_support_files(ranking_table_path: Path, merged_pockets_path: Path) -> None:
    if not ranking_table_path.exists():
        raise Stage6ValidationError("invalid_stage5_ranking", "Stage 5 ranking table is missing")
    if not merged_pockets_path.exists():
        raise Stage6ValidationError("invalid_stage5_ranking", "Stage 5 merged pockets are missing")


def _select_top_ranked(
    ranking: list[RankedPocketAdapter],
    tolerance: float = 1e-12,
) -> tuple[RankedPocketAdapter, list[RankedPocketAdapter]]:
    best_score = max(item.ranking_score for item in ranking)
    tied = [item for item in ranking if abs(item.ranking_score - best_score) <= tolerance]
    ordered = sorted(
        tied,
        key=lambda item: (0 if item.pocket_kind == "merged" else 1, item.result_id),
    )
    return ordered[0], ordered


def _load_candidates(path: Path) -> list[FpocketCandidate]:
    if not path.exists():
        raise Stage6ValidationError("selected_result_not_found", "Stage 4 candidates missing")
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [FpocketCandidate.model_validate(item) for item in payload["candidates"]]


def _parse_structure(structure_path: Path, settings: AppSettings) -> StructureParseResult:
    manager = JobManager(settings)
    workspace = manager.create_job()
    artifact = manager.save_input_file(
        workspace.job_id,
        structure_path.name,
        structure_path.read_bytes(),
        provenance="GSK3B Stage 6 validation structure input",
    )
    return StructureParser(manager).parse_structure(workspace.job_id, artifact)


def _resolve_geometry(
    selected: RankedPocketAdapter,
    candidates: list[FpocketCandidate],
    structure: StructureParseResult,
) -> SelectedPocketGeometry:
    by_id = {candidate.candidate_id: candidate for candidate in candidates}
    try:
        selected_candidates = [
            by_id[candidate_id] for candidate_id in selected.source_component_ids
        ]
    except KeyError as error:
        raise Stage6ValidationError("selected_result_not_found", str(error)) from error
    alpha_spheres = [
        sphere
        for candidate in selected_candidates
        for sphere in candidate.alpha_spheres
    ]
    if not alpha_spheres:
        raise Stage6ValidationError("no_alpha_spheres", "selected result has no alpha spheres")
    selected_residue_keys = {
        _identity_key(residue)
        for candidate in selected_candidates
        for residue in candidate.residues
    }
    pocket_atoms = [
        atom
        for record in structure.residue_records
        if _identity_key(record.identity) in selected_residue_keys
        for atom in record.heavy_atom_coordinates
    ]
    if not pocket_atoms:
        raise Stage6ValidationError(
            "selected_geometry_missing",
            "selected pocket residues could not be resolved to structure atoms",
        )
    protein_atoms = [
        atom
        for record in structure.residue_records
        for atom in record.heavy_atom_coordinates
    ]
    return SelectedPocketGeometry(
        selected=selected,
        candidates=selected_candidates,
        alpha_spheres=alpha_spheres,
        pocket_heavy_atoms=pocket_atoms,
        protein_heavy_atoms=protein_atoms,
    )


def _generate_grid(
    geometry: SelectedPocketGeometry,
    settings: AppSettings,
) -> dict[str, Any]:
    grid_settings = settings.grid
    box = build_bounding_box(geometry.alpha_spheres, geometry.pocket_heavy_atoms)
    estimated = estimate_grid_point_count(box, grid_settings.grid_spacing_angstrom)
    if estimated > grid_settings.maximum_grid_points:
        raise Stage6ValidationError(
            "grid_size_limit_exceeded",
            f"grid would allocate {estimated} points",
        )
    raw_points = _regular_grid_points(box, grid_settings.grid_spacing_angstrom)
    sphere_points = filter_points_inside_alpha_spheres(raw_points, geometry.alpha_spheres)
    warnings: list[str] = []
    hull_points = sphere_points
    hull_removed = 0
    if grid_settings.convex_hull_enabled:
        hull_result = filter_points_by_convex_hull(
            points=sphere_points,
            hull_atoms=geometry.pocket_heavy_atoms,
        )
        hull_points = hull_result.retained_points
        hull_removed = hull_result.removed_count
        warnings.extend(f"{item.code}: {item.message}" for item in hull_result.warnings)
    final_points = hull_points
    steric_removed = 0
    if grid_settings.van_der_waals_clash_filtering_enabled:
        steric_result = filter_steric_clashes(
            points=hull_points,
            protein_atoms=geometry.protein_heavy_atoms,
            clash_tolerance_angstrom=grid_settings.clash_tolerance_angstrom,
        )
        final_points = steric_result.retained_points
        steric_removed = steric_result.removed_count
        warnings.extend(f"{item.code}: {item.message}" for item in steric_result.warnings)
    if not final_points:
        raise Stage6ValidationError("empty_final_grid", "final grid contains no retained points")
    return {
        "bounding_box": box,
        "estimated_count": estimated,
        "raw_points": raw_points,
        "sphere_points": sphere_points,
        "hull_points": hull_points,
        "final_points": final_points,
        "hull_removed": hull_removed,
        "steric_removed": steric_removed,
        "warnings": warnings,
    }


def _regular_grid_points(box: GridBoundingBox, spacing: float) -> list[GridPoint]:
    return [
        GridPoint(coordinate=AtomCoordinate(x=x, y=y, z=z, atom_name="GP"))
        for x in _axis_values(box.min_x, box.max_x, spacing)
        for y in _axis_values(box.min_y, box.max_y, spacing)
        for z in _axis_values(box.min_z, box.max_z, spacing)
    ]


def _axis_values(minimum: float, maximum: float, spacing: float) -> list[float]:
    count = int(math.floor(((maximum - minimum) / spacing) + 1e-9)) + 1
    return [round(minimum + index * spacing, 10) for index in range(count)]


def _docking_box(points: list[GridPoint], spacing: float) -> DockingBox:
    xs = [point.coordinate.x for point in points]
    ys = [point.coordinate.y for point in points]
    zs = [point.coordinate.z for point in points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    size_x = max_x - min_x
    size_y = max_y - min_y
    size_z = max_z - min_z
    if size_x <= 0.0 or size_y <= 0.0 or size_z <= 0.0:
        raise Stage6ValidationError("empty_final_grid", "docking box has non-positive dimension")
    return DockingBox(
        center_x=(min_x + max_x) / 2.0,
        center_y=(min_y + max_y) / 2.0,
        center_z=(min_z + max_z) / 2.0,
        size_x=size_x,
        size_y=size_y,
        size_z=size_z,
        min_x=min_x,
        min_y=min_y,
        min_z=min_z,
        max_x=max_x,
        max_y=max_y,
        max_z=max_z,
        grid_spacing_angstrom=spacing,
        final_grid_point_count=len(points),
    )


def _nearest_protein_distances(
    points: list[GridPoint],
    atoms: list[AtomCoordinate],
) -> tuple[float | None, float | None]:
    if not points or not atoms:
        return None, None
    distances = [
        min(_distance(point.coordinate, atom) for atom in atoms)
        for point in points
    ]
    return min(distances), max(distances)


def _write_outputs(
    *,
    report_directory: Path,
    selected: RankedPocketAdapter,
    tied: list[RankedPocketAdapter],
    geometry: SelectedPocketGeometry,
    audit: dict[str, Any],
    docking_box: DockingBox,
    nearest_distances: tuple[float | None, float | None],
    timings: dict[str, float],
) -> dict[str, Path]:
    outputs = _expected_outputs(report_directory)
    xyz = _xyz_content(audit["final_points"])
    csv_text = _csv_content(audit["final_points"])
    pdb_text = _pdb_content(audit["final_points"])
    _write_text(outputs["selected_pocket_grid_xyz"], xyz)
    _write_text(outputs["selected_pocket_grid_csv"], csv_text)
    _write_text(outputs["selected_pocket_grid_pdb"], pdb_text)
    checksum = _combined_checksum([xyz, csv_text, pdb_text])
    _write_json(outputs["selected_ranked_pocket"], _selected_payload(selected, tied, geometry))
    _write_json(outputs["docking_box"], docking_box.model_dump(mode="json"))
    _write_text(outputs["vina_conf"], _vina_conf(docking_box))
    _write_text(outputs["gnina_box"], _gnina_box(docking_box))
    metrics = _metrics(
        selected=selected,
        tied=tied,
        geometry=geometry,
        audit=audit,
        docking_box=docking_box,
        nearest_distances=nearest_distances,
        checksum=checksum,
        timings=timings,
    )
    _write_json(outputs["grid_generation_audit"], _audit_payload(audit, checksum))
    _write_json(outputs["stage6_metrics"], metrics.model_dump(mode="json"))
    _write_text(outputs["summary"], _summary(metrics, outputs))
    return outputs


def _metrics(
    *,
    selected: RankedPocketAdapter,
    tied: list[RankedPocketAdapter],
    geometry: SelectedPocketGeometry,
    audit: dict[str, Any],
    docking_box: DockingBox,
    nearest_distances: tuple[float | None, float | None],
    checksum: str,
    timings: dict[str, float],
) -> Stage6Metrics:
    failures = _failed_checks(geometry, audit, docking_box)
    min_distance, max_distance = nearest_distances
    box = audit["bounding_box"]
    return Stage6Metrics(
        technical_execution_passed=True,
        scientific_validation_passed=not failures,
        stage_passed=not failures,
        selected_result_id=selected.result_id,
        merged_status=selected.pocket_kind,
        source_candidate_ids=selected.source_component_ids,
        represented_chains=selected.chains_represented,
        ranking_score=selected.ranking_score,
        score_label=selected.score_label,
        equivalent_chain_ambiguity=len(tied) > 1 or len(selected.chains_represented) > 1,
        alpha_sphere_count=len(geometry.alpha_spheres),
        pocket_heavy_atom_count=len(geometry.pocket_heavy_atoms),
        grid_spacing_angstrom=docking_box.grid_spacing_angstrom,
        estimated_preallocation_grid_count=audit["estimated_count"],
        initial_allocated_point_count=len(audit["raw_points"]),
        alpha_sphere_retained_count=len(audit["sphere_points"]),
        convex_hull_removed_count=audit["hull_removed"],
        steric_filter_removed_count=audit["steric_removed"],
        final_grid_point_count=len(audit["final_points"]),
        initial_bounding_box_dimensions={
            "size_x": box.max_x - box.min_x,
            "size_y": box.max_y - box.min_y,
            "size_z": box.max_z - box.min_z,
        },
        final_docking_box_center={
            "center_x": docking_box.center_x,
            "center_y": docking_box.center_y,
            "center_z": docking_box.center_z,
        },
        final_docking_box_dimensions={
            "size_x": docking_box.size_x,
            "size_y": docking_box.size_y,
            "size_z": docking_box.size_z,
        },
        minimum_nearest_protein_atom_distance=min_distance,
        maximum_nearest_protein_atom_distance=max_distance,
        deterministic_output_checksum=checksum,
        warning_count=len(audit["warnings"]),
        warnings=audit["warnings"],
        failed_checks=failures,
        runtime_seconds_by_substage=timings,
    )


def _failed_checks(
    geometry: SelectedPocketGeometry,
    audit: dict[str, Any],
    docking_box: DockingBox,
) -> list[str]:
    failures: list[str] = []
    if not geometry.alpha_spheres:
        failures.append("no_alpha_spheres")
    if not audit["final_points"]:
        failures.append("empty_final_grid")
    if any(
        value <= 0.0
        for value in [docking_box.size_x, docking_box.size_y, docking_box.size_z]
    ):
        failures.append("non_positive_docking_box_dimensions")
    return failures


def _selected_payload(
    selected: RankedPocketAdapter,
    tied: list[RankedPocketAdapter],
    geometry: SelectedPocketGeometry,
) -> dict[str, Any]:
    return {
        "selected_result": selected.model_dump(mode="json"),
        "tied_result_ids": [item.result_id for item in tied],
        "tie_or_ambiguity_state": len(tied) > 1,
        "source_candidates": [
            candidate.model_dump(mode="json") for candidate in geometry.candidates
        ],
        "source_reference": _selected_reference(geometry).model_dump(mode="json"),
    }


def _selected_reference(geometry: SelectedPocketGeometry) -> SelectedPocketReference:
    return SelectedPocketReference(
        kind="merged" if geometry.selected.pocket_kind == "merged" else "unmerged",
        selected_result_id=geometry.selected.result_id,
        source_component_ids=geometry.selected.source_component_ids,
        chain_ids=geometry.selected.chains_represented,
        source_files=[
            artifact
            for candidate in geometry.candidates
            for artifact in [candidate.pocket_atom_file, *candidate.source_files]
        ],
        provenance="gsk3b_stage6_selected_ranked_pocket",
    )


def _audit_payload(audit: dict[str, Any], checksum: str) -> dict[str, Any]:
    box = audit["bounding_box"]
    return {
        "bounding_box": box.model_dump(mode="json"),
        "estimated_preallocation_grid_count": audit["estimated_count"],
        "initial_allocated_point_count": len(audit["raw_points"]),
        "alpha_sphere_retained_count": len(audit["sphere_points"]),
        "convex_hull_retained_count": len(audit["hull_points"]),
        "convex_hull_removed_count": audit["hull_removed"],
        "steric_filter_removed_count": audit["steric_removed"],
        "final_grid_point_count": len(audit["final_points"]),
        "warnings": audit["warnings"],
        "checksum": checksum,
    }


def _summary(metrics: Stage6Metrics, outputs: dict[str, Path]) -> str:
    lines = [
        "# GSK3B Stage 6 Grid Generation",
        "",
        f"- Technical execution passed: {'yes' if metrics.technical_execution_passed else 'no'}",
        (
            "- Scientific validation passed: "
            f"{'yes' if metrics.scientific_validation_passed else 'no'}"
        ),
        f"- Stage 6 passed: {'yes' if metrics.stage_passed else 'no'}",
        f"- Selected ranked result: {metrics.selected_result_id or 'none'}",
        f"- Ranking score: {_fmt(metrics.ranking_score)}",
        f"- Score label: {metrics.score_label}",
        f"- Merged/unmerged status: {metrics.merged_status or 'none'}",
        f"- Source candidate IDs: {', '.join(metrics.source_candidate_ids) or 'none'}",
        f"- Chain IDs: {', '.join(metrics.represented_chains) or 'none'}",
        f"- Equivalent-chain ambiguity: {'yes' if metrics.equivalent_chain_ambiguity else 'no'}",
        f"- Alpha-sphere count: {metrics.alpha_sphere_count}",
        f"- Pocket heavy-atom count: {metrics.pocket_heavy_atom_count}",
        f"- Grid spacing: {metrics.grid_spacing_angstrom:.3f}",
        f"- Initial allocated points: {metrics.initial_allocated_point_count}",
        f"- Alpha-sphere retained points: {metrics.alpha_sphere_retained_count}",
        f"- Convex-hull removed points: {metrics.convex_hull_removed_count}",
        f"- Steric-filter removed points: {metrics.steric_filter_removed_count}",
        f"- Final grid-point count: {metrics.final_grid_point_count}",
        f"- Docking-box center: {metrics.final_docking_box_center}",
        f"- Docking-box dimensions: {metrics.final_docking_box_dimensions}",
        f"- Checksum: {metrics.deterministic_output_checksum or 'missing'}",
        "",
        "## Output Files",
        *[f"- {path.name}" for path in outputs.values()],
        "",
        "## Warnings",
        *([f"- {warning}" for warning in metrics.warnings] or ["- None"]),
        "",
        "## Failed Checks",
        *([f"- {failure}" for failure in metrics.failed_checks] or ["- None"]),
        "",
        "No ligand-coordinate validation, docking, visualization, Streamlit, GROBID, "
        "Ollama, Fpocket execution, matching, merging, or ranking occurred.",
    ]
    return "\n".join(lines) + "\n"


def _xyz_content(points: list[GridPoint]) -> str:
    lines = [str(len(points)), "pocket_platform selected pocket grid"]
    lines.extend(
        f"X {point.coordinate.x:.3f} {point.coordinate.y:.3f} {point.coordinate.z:.3f}"
        for point in points
    )
    return "\n".join(lines) + "\n"


def _csv_content(points: list[GridPoint]) -> str:
    rows = ["point_id,x,y,z,source_alpha_sphere_id"]
    rows.extend(
        (
            f"{index},{point.coordinate.x:.6f},{point.coordinate.y:.6f},"
            f"{point.coordinate.z:.6f},{point.source_alpha_sphere_id or ''}"
        )
        for index, point in enumerate(points, start=1)
    )
    return "\n".join(rows) + "\n"


def _pdb_content(points: list[GridPoint]) -> str:
    lines = []
    for index, point in enumerate(points, start=1):
        lines.append(
            "HETATM"
            f"{index:5d}  GP  GRD A{index:4d}    "
            f"{point.coordinate.x:8.3f}{point.coordinate.y:8.3f}{point.coordinate.z:8.3f}"
            "  1.00  0.00           X"
        )
    lines.append("END")
    return "\n".join(lines) + "\n"


def _vina_conf(box: DockingBox) -> str:
    return (
        f"center_x = {box.center_x:.6f}\n"
        f"center_y = {box.center_y:.6f}\n"
        f"center_z = {box.center_z:.6f}\n"
        f"size_x = {box.size_x:.6f}\n"
        f"size_y = {box.size_y:.6f}\n"
        f"size_z = {box.size_z:.6f}\n"
    )


def _gnina_box(box: DockingBox) -> str:
    return json.dumps(
        {
            "center": [box.center_x, box.center_y, box.center_z],
            "size": [box.size_x, box.size_y, box.size_z],
        },
        sort_keys=True,
    ) + "\n"


def _combined_checksum(contents: list[str]) -> str:
    digest = hashlib.sha256()
    for content in contents:
        digest.update(content.encode("utf-8"))
    return digest.hexdigest()


def _identity_key(identity: ResidueIdentity) -> tuple[str | None, str, int, str | None]:
    return (
        identity.chain_id,
        identity.residue_name,
        identity.residue_number,
        identity.insertion_code,
    )


def _distance(first: AtomCoordinate, second: AtomCoordinate) -> float:
    return math.sqrt(
        ((first.x - second.x) ** 2)
        + ((first.y - second.y) ** 2)
        + ((first.z - second.z) ** 2)
    )


def _write_json(path: Path, payload: object) -> None:
    atomic_write_bytes(
        path,
        json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"),
    )


def _write_text(path: Path, content: str) -> None:
    atomic_write_bytes(path, content.encode("utf-8"))


def _prepare_report_directory(report_directory: Path) -> None:
    report_directory.mkdir(parents=True, exist_ok=True)
    for name in REQUIRED_OUTPUT_NAMES:
        (report_directory / name).unlink(missing_ok=True)


def _expected_outputs(report_directory: Path) -> dict[str, Path]:
    return {
        "selected_ranked_pocket": report_directory / "selected_ranked_pocket.json",
        "grid_generation_audit": report_directory / "grid_generation_audit.json",
        "docking_box": report_directory / "docking_box.json",
        "selected_pocket_grid_xyz": report_directory / "selected_pocket_grid.xyz",
        "selected_pocket_grid_csv": report_directory / "selected_pocket_grid.csv",
        "selected_pocket_grid_pdb": report_directory / "selected_pocket_grid.pdb",
        "vina_conf": report_directory / "vina.conf",
        "gnina_box": report_directory / "gnina_box.txt",
        "stage6_metrics": report_directory / "stage6_metrics.json",
        "summary": report_directory / "stage6_summary.md",
    }


def _timed(timings: dict[str, float], name: str, callback: Any) -> Any:
    started = perf_counter()
    result = callback()
    timings[name] = round(perf_counter() - started, 6)
    return result


def _fmt(value: float | None) -> str:
    return "missing" if value is None else f"{value:.6f}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structure", type=Path, default=DEFAULT_STRUCTURE_PATH)
    parser.add_argument("--fpocket-candidates", type=Path, default=DEFAULT_STAGE4_CANDIDATES)
    parser.add_argument("--ranking", type=Path, default=DEFAULT_STAGE5_RANKING)
    parser.add_argument("--ranking-table", type=Path, default=DEFAULT_STAGE5_RANKING_TABLE)
    parser.add_argument("--merged-pockets", type=Path, default=DEFAULT_STAGE5_MERGED)
    parser.add_argument("--report-directory", type=Path, default=DEFAULT_REPORT_DIR)
    args = parser.parse_args()
    result = run_stage6_gsk3b_grid_generation(
        structure_path=args.structure,
        fpocket_candidates_path=args.fpocket_candidates,
        ranking_path=args.ranking,
        ranking_table_path=args.ranking_table,
        merged_pockets_path=args.merged_pockets,
        report_directory=args.report_directory,
    )
    print(f"Summary: {(result.report_directory / 'stage6_summary.md').as_posix()}")
    print(f"Stage 6 passed: {'yes' if result.stage_passed else 'no'}")
    return 0 if result.stage_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
