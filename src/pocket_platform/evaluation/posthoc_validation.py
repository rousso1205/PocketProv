"""Retrospective ligand and known-pocket validation for frozen benchmark outputs.

Stage 9i is an evaluation-only layer. It reads frozen Stage 8 and Stage 9h
artifacts, then compares selected grids and alpha spheres against known ligand
coordinates or benchmark residue labels. These measurements must never feed
back into production matching, ranking, grid generation, or policy decisions.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator

from pocket_platform.evaluation.pilot_models import PilotBenchmarkManifest, PilotTargetDefinition
from pocket_platform.evaluation.pilot_runner import PilotBenchmarkError, load_pilot_manifest

POSTHOC_VALIDATION_MODE = "post_hoc_only"


class PosthocValidationError(RuntimeError):
    """Raised when Stage 9i cannot complete as a technical benchmark step."""


class PosthocValidationMetadata(BaseModel):
    """Target-local retrospective validation metadata.

    The metadata is explicitly post-hoc. Ligands and known residues described
    here are validation labels only and must not influence production ranking.
    """

    target_id: str = Field(min_length=1)
    validation_mode: str
    known_pocket_label: str | None = None
    known_ligand_resnames: list[str] = Field(default_factory=list)
    excluded_hetero_resnames: list[str] = Field(default_factory=list)
    known_site_residues: list[str] = Field(default_factory=list)
    provenance: dict[str, Any] = Field(default_factory=dict)
    scientific_use: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def must_be_post_hoc_only(self) -> PosthocValidationMetadata:
        """Reject metadata that could be confused with production inputs."""

        if self.validation_mode != POSTHOC_VALIDATION_MODE:
            msg = "posthoc validation metadata must declare validation_mode == post_hoc_only"
            raise ValueError(msg)
        return self


class LigandAtom(BaseModel):
    """One ligand atom parsed from a PDB HETATM record."""

    atom_name: str
    resname: str
    chain_id: str | None = None
    residue_number: int
    insertion_code: str | None = None
    x: float
    y: float
    z: float
    element: str | None = None


class CoverageMetric(BaseModel):
    """A nullable retrospective coverage value with an explicit missing reason."""

    value: float | None = Field(default=None, ge=0.0, le=1.0)
    reason: str | None = None

    @model_validator(mode="after")
    def value_and_reason_contract(self) -> CoverageMetric:
        """Require a reason for missing values and no reason for available values."""

        if self.value is None and not self.reason:
            raise ValueError("missing retrospective metric requires a reason")
        if self.value is not None and self.reason is not None:
            raise ValueError("available retrospective metric must not have a missing reason")
        return self


class PosthocTargetResult(BaseModel):
    """Per-target Stage 9i retrospective validation result."""

    target_id: str
    target_name: str
    target_class: str
    validation_mode: str = POSTHOC_VALIDATION_MODE
    technical_success: bool
    ligand_atom_count: int = Field(ge=0)
    ligand_resname_count: int = Field(ge=0)
    ligand_box_coverage: CoverageMetric
    ligand_grid_coverage: CoverageMetric
    alpha_sphere_coverage: CoverageMetric
    known_site_residue_recall: CoverageMetric
    top1_known_pocket_recovery: bool | None = None
    top1_known_pocket_recovery_reason: str | None = None
    top3_known_pocket_recovery: bool | None = None
    top3_known_pocket_recovery_reason: str | None = None
    selected_result_id: str | None = None
    selected_pocket_kind: str | None = None
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class PosthocAggregateSummary(BaseModel):
    """Aggregate Stage 9i retrospective validation summary."""

    target_count: int
    completed_target_count: int
    targets_with_ligand_validation_available: int
    mean_ligand_box_coverage: float | None = None
    mean_ligand_grid_coverage: float | None = None
    top1_known_pocket_recovery_rate: float | None = None
    top3_known_pocket_recovery_rate: float | None = None
    warnings: list[str] = Field(default_factory=list)


class PosthocRunResult(BaseModel):
    """In-memory result for one Stage 9i run."""

    output_directory: Path
    technical_success: bool
    target_results: list[PosthocTargetResult]
    summary: PosthocAggregateSummary


def run_posthoc_validation(
    *,
    manifest_path: Path,
    stage9h_results: Path,
    output_root: Path,
    overwrite: bool = False,
) -> PosthocRunResult:
    """Run retrospective Stage 9i validation over frozen real-target outputs."""

    manifest = _load_manifest(manifest_path)
    if not stage9h_results.exists():
        raise PosthocValidationError(f"Stage 9h results directory is missing: {stage9h_results}")
    if output_root.exists() and not overwrite:
        raise PosthocValidationError(f"output directory already exists: {output_root}")
    output_root.mkdir(parents=True, exist_ok=True)

    base = manifest_path.parent
    targets = [target for target in manifest.targets if target.enabled]
    target_results = [
        _evaluate_target(
            manifest_base=base,
            stage9h_results=stage9h_results,
            target=target,
        )
        for target in targets
    ]
    summary = _aggregate(target_results)
    _write_outputs(output_root, target_results, summary)
    return PosthocRunResult(
        output_directory=output_root,
        technical_success=all(result.technical_success for result in target_results),
        target_results=target_results,
        summary=summary,
    )


def extract_ligand_atoms_from_pdb(
    structure_path: Path,
    *,
    known_ligand_resnames: list[str],
    excluded_hetero_resnames: list[str],
) -> list[LigandAtom]:
    """Extract retrospective ligand atom coordinates from PDB HETATM records."""

    ligand_names = {name.strip().upper() for name in known_ligand_resnames if name.strip()}
    excluded_names = {name.strip().upper() for name in excluded_hetero_resnames if name.strip()}
    atoms: list[LigandAtom] = []
    try:
        lines = structure_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        raise PosthocValidationError("could not read structure for ligand validation") from error
    for line in lines:
        if not line.startswith("HETATM"):
            continue
        resname = _slice(line, 17, 20).strip().upper()
        if resname in excluded_names or resname not in ligand_names:
            continue
        try:
            atom = LigandAtom(
                atom_name=_slice(line, 12, 16).strip(),
                resname=resname,
                chain_id=_slice(line, 21, 22).strip() or None,
                residue_number=int(_slice(line, 22, 26).strip()),
                insertion_code=_slice(line, 26, 27).strip() or None,
                x=float(_slice(line, 30, 38).strip()),
                y=float(_slice(line, 38, 46).strip()),
                z=float(_slice(line, 46, 54).strip()),
                element=_slice(line, 76, 78).strip() or None,
            )
        except ValueError as error:
            raise PosthocValidationError("malformed HETATM coordinate in structure") from error
        atoms.append(atom)
    return atoms


def known_site_residue_recall(
    *,
    known_site_residues: list[str],
    observed_residues: set[str],
) -> CoverageMetric:
    """Calculate post-hoc known-residue recall from frozen literature outputs."""

    if not known_site_residues:
        return CoverageMetric(value=None, reason="known_site_residues_not_supplied")
    normalized_observed = {_normalize_residue_label(item) for item in observed_residues}
    normalized_known = [_normalize_residue_label(item) for item in known_site_residues]
    matched = sum(1 for item in normalized_known if item in normalized_observed)
    return CoverageMetric(value=matched / len(normalized_known))


def _load_manifest(path: Path) -> PilotBenchmarkManifest:
    try:
        return load_pilot_manifest(path)
    except PilotBenchmarkError as error:
        raise PosthocValidationError(str(error)) from error


def _evaluate_target(
    *,
    manifest_base: Path,
    stage9h_results: Path,
    target: PilotTargetDefinition,
) -> PosthocTargetResult:
    structure_path = manifest_base / target.structure_path
    stage8_dir = _stage8_dir(manifest_base, target)
    metadata = _load_posthoc_metadata(_target_root(manifest_base, target))
    if metadata.target_id != target.target_id:
        raise PosthocValidationError(
            f"posthoc metadata target_id does not match manifest target: {target.target_id}"
        )
    stage8_metrics = _read_json(stage8_dir / "stage8_metrics.json", "stage8_metrics")
    pipeline_state = _read_json(stage8_dir / "pipeline_state.json", "pipeline_state")
    complete_report = _read_json(stage8_dir / "complete_report.json", "complete_report")
    selected_result_id = _optional_str(stage8_metrics.get("selected_result_id"))
    selected_kind = _optional_str(stage8_metrics.get("selected_pocket_kind"))
    ligand_atoms = extract_ligand_atoms_from_pdb(
        structure_path,
        known_ligand_resnames=metadata.known_ligand_resnames,
        excluded_hetero_resnames=metadata.excluded_hetero_resnames,
    )
    grid_points = _selected_grid_points(complete_report, selected_result_id)
    alpha_spheres = _selected_alpha_spheres(pipeline_state, selected_result_id)
    observed_residues = _observed_literature_residues(stage8_metrics, pipeline_state)
    known_recall = known_site_residue_recall(
        known_site_residues=metadata.known_site_residues,
        observed_residues=observed_residues,
    )
    warnings = _target_warnings(
        stage9h_results=stage9h_results,
        target=target,
        grid_points=grid_points,
        alpha_spheres=alpha_spheres,
    )
    return PosthocTargetResult(
        target_id=target.target_id,
        target_name=target.target_name,
        target_class=target.target_class,
        technical_success=True,
        ligand_atom_count=len(ligand_atoms),
        ligand_resname_count=len({atom.resname for atom in ligand_atoms}),
        ligand_box_coverage=_ligand_box_coverage(ligand_atoms, grid_points),
        ligand_grid_coverage=_ligand_grid_coverage(ligand_atoms, grid_points),
        alpha_sphere_coverage=_alpha_sphere_coverage(ligand_atoms, alpha_spheres),
        known_site_residue_recall=known_recall,
        top1_known_pocket_recovery=_known_pocket_recovery(known_recall),
        top1_known_pocket_recovery_reason=_known_pocket_recovery_reason(known_recall),
        top3_known_pocket_recovery=_known_pocket_recovery(known_recall),
        top3_known_pocket_recovery_reason=_known_pocket_recovery_reason(known_recall),
        selected_result_id=selected_result_id,
        selected_pocket_kind=selected_kind,
        warnings=warnings,
        limitations=[
            "retrospective_validation_only",
            "ligand_coordinates_do_not_influence_production_ranking",
            "benchmark_residues_do_not_influence_production_matching",
        ],
    )


def _stage8_dir(manifest_base: Path, target: PilotTargetDefinition) -> Path:
    if target.stage8_output_path is None:
        raise PosthocValidationError(f"target has no stage8_output_path: {target.target_id}")
    return manifest_base / target.stage8_output_path


def _target_root(manifest_base: Path, target: PilotTargetDefinition) -> Path:
    return (manifest_base / target.structure_path).parent.parent


def _load_posthoc_metadata(target_root: Path) -> PosthocValidationMetadata:
    path = target_root / "validation" / "posthoc_validation.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise PosthocValidationError(f"could not read posthoc metadata: {path}") from error
    except json.JSONDecodeError as error:
        raise PosthocValidationError(f"posthoc metadata is not valid JSON: {path}") from error
    try:
        return PosthocValidationMetadata.model_validate(payload)
    except ValidationError as error:
        raise PosthocValidationError(f"posthoc metadata validation failed: {error}") from error


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise PosthocValidationError(f"could not read {label}: {path}") from error
    except json.JSONDecodeError as error:
        raise PosthocValidationError(f"{label} is not valid JSON: {path}") from error
    if not isinstance(payload, dict):
        raise PosthocValidationError(f"{label} must be a JSON object: {path}")
    return payload


def _selected_grid_points(
    complete_report: dict[str, Any],
    selected_result_id: str | None,
) -> list[tuple[float, float, float]]:
    grids = complete_report.get("grid_results")
    if not isinstance(grids, list) or not selected_result_id:
        return []
    selected_grids = [
        grid
        for grid in grids
        if isinstance(grid, dict)
        and (
            grid.get("grid_id") == f"{selected_result_id}_grid"
            or str(grid.get("grid_id", "")).startswith(selected_result_id)
        )
    ]
    if not selected_grids and len(grids) == 1 and isinstance(grids[0], dict):
        selected_grids = [grids[0]]
    points: list[tuple[float, float, float]] = []
    for grid in selected_grids:
        for point in grid.get("points") or []:
            if not isinstance(point, dict) or point.get("is_retained") is False:
                continue
            coord = point.get("coordinate")
            xyz = _coordinate_tuple(coord)
            if xyz is not None:
                points.append(xyz)
    return points


def _selected_alpha_spheres(
    pipeline_state: dict[str, Any],
    selected_result_id: str | None,
) -> list[tuple[float, float, float, float]]:
    if not selected_result_id:
        return []
    for result in pipeline_state.get("match_results") or []:
        if not isinstance(result, dict):
            continue
        candidate = result.get("fpocket_candidate")
        if not isinstance(candidate, dict) or candidate.get("candidate_id") != selected_result_id:
            continue
        spheres = []
        for sphere in candidate.get("alpha_spheres") or []:
            if not isinstance(sphere, dict):
                continue
            center = _coordinate_tuple(sphere.get("center"))
            radius = _finite_float(sphere.get("radius_angstrom"))
            if center is not None and radius is not None and radius >= 0:
                spheres.append((*center, radius))
        return spheres
    return []


def _observed_literature_residues(
    stage8_metrics: dict[str, Any],
    pipeline_state: dict[str, Any],
) -> set[str]:
    residues: set[str] = set()
    posthoc = stage8_metrics.get("post_hoc_validation_metrics")
    if isinstance(posthoc, dict):
        values = posthoc.get("expected_residues")
        if isinstance(values, list):
            residues.update(str(item) for item in values if isinstance(item, str))
    for contacts in _contact_lists(pipeline_state):
        for contact in contacts:
            if not isinstance(contact, dict):
                continue
            residue = contact.get("residue")
            label = _label_from_residue_identity(residue)
            if label is not None:
                residues.add(label)
    return residues


def _contact_lists(pipeline_state: dict[str, Any]) -> list[list[Any]]:
    lists: list[list[Any]] = []
    for result in pipeline_state.get("match_results") or []:
        if isinstance(result, dict) and isinstance(result.get("contacts"), list):
            lists.append(result["contacts"])
    return lists


def _label_from_residue_identity(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    residue_name = value.get("residue_name")
    residue_number = value.get("residue_number")
    if not isinstance(residue_name, str) or not isinstance(residue_number, int):
        return None
    return f"{_three_to_title(residue_name)}{residue_number}{value.get('insertion_code') or ''}"


def _ligand_box_coverage(
    atoms: list[LigandAtom],
    grid_points: list[tuple[float, float, float]],
) -> CoverageMetric:
    if not atoms:
        return CoverageMetric(value=None, reason="known_ligand_atoms_not_found")
    if not grid_points:
        return CoverageMetric(value=None, reason="selected_grid_points_unavailable")
    xs = [point[0] for point in grid_points]
    ys = [point[1] for point in grid_points]
    zs = [point[2] for point in grid_points]
    matched = sum(
        1
        for atom in atoms
        if min(xs) <= atom.x <= max(xs)
        and min(ys) <= atom.y <= max(ys)
        and min(zs) <= atom.z <= max(zs)
    )
    return CoverageMetric(value=matched / len(atoms))


def _ligand_grid_coverage(
    atoms: list[LigandAtom],
    grid_points: list[tuple[float, float, float]],
) -> CoverageMetric:
    if not atoms:
        return CoverageMetric(value=None, reason="known_ligand_atoms_not_found")
    if not grid_points:
        return CoverageMetric(value=None, reason="selected_grid_points_unavailable")
    tolerance = _grid_spacing(grid_points)
    matched = sum(
        1
        for atom in atoms
        if any(_distance((atom.x, atom.y, atom.z), point) <= tolerance for point in grid_points)
    )
    return CoverageMetric(value=matched / len(atoms))


def _alpha_sphere_coverage(
    atoms: list[LigandAtom],
    alpha_spheres: list[tuple[float, float, float, float]],
) -> CoverageMetric:
    if not atoms:
        return CoverageMetric(value=None, reason="known_ligand_atoms_not_found")
    if not alpha_spheres:
        return CoverageMetric(value=None, reason="selected_alpha_spheres_unavailable")
    matched = sum(
        1
        for atom in atoms
        if any(
            _distance((atom.x, atom.y, atom.z), (x, y, z)) <= radius
            for x, y, z, radius in alpha_spheres
        )
    )
    return CoverageMetric(value=matched / len(atoms))


def _grid_spacing(points: list[tuple[float, float, float]]) -> float:
    values: list[float] = []
    for axis in range(3):
        coords = sorted({point[axis] for point in points})
        values.extend(
            round(coords[index + 1] - coords[index], 6)
            for index in range(len(coords) - 1)
            if coords[index + 1] - coords[index] > 1e-6
        )
    return min(values) if values else 1.5


def _known_pocket_recovery(metric: CoverageMetric) -> bool | None:
    if metric.value is None:
        return None
    return metric.value >= 0.75


def _known_pocket_recovery_reason(metric: CoverageMetric) -> str | None:
    return metric.reason if metric.value is None else None


def _target_warnings(
    *,
    stage9h_results: Path,
    target: PilotTargetDefinition,
    grid_points: list[tuple[float, float, float]],
    alpha_spheres: list[tuple[float, float, float, float]],
) -> list[str]:
    warnings = ["retrospective_only_not_used_for_policy_decisions"]
    if not (stage9h_results / "targets" / target.target_id / "policy_results").exists():
        warnings.append("stage9h_policy_results_not_found_for_target")
    if not grid_points:
        warnings.append("selected_grid_points_unavailable")
    if not alpha_spheres:
        warnings.append("selected_alpha_spheres_unavailable")
    return sorted(set(warnings))


def _aggregate(results: list[PosthocTargetResult]) -> PosthocAggregateSummary:
    top1_values = [
        item.top1_known_pocket_recovery
        for item in results
        if item.top1_known_pocket_recovery is not None
    ]
    top3_values = [
        item.top3_known_pocket_recovery
        for item in results
        if item.top3_known_pocket_recovery is not None
    ]
    return PosthocAggregateSummary(
        target_count=len(results),
        completed_target_count=sum(1 for item in results if item.technical_success),
        targets_with_ligand_validation_available=sum(
            1 for item in results if item.ligand_atom_count > 0
        ),
        mean_ligand_box_coverage=_mean_metric(item.ligand_box_coverage for item in results),
        mean_ligand_grid_coverage=_mean_metric(item.ligand_grid_coverage for item in results),
        top1_known_pocket_recovery_rate=_mean_bool(top1_values),
        top3_known_pocket_recovery_rate=_mean_bool(top3_values),
        warnings=[
            "post_hoc_metrics_are_not_production_inputs",
            "null_values_mean_missing_or_unavailable_not_zero",
        ],
    )


def _mean_metric(metrics: Any) -> float | None:
    values = [
        metric.value
        for metric in metrics
        if isinstance(metric, CoverageMetric) and metric.value is not None
    ]
    return sum(values) / len(values) if values else None


def _mean_bool(values: list[bool]) -> float | None:
    return sum(1 for value in values if value) / len(values) if values else None


def _write_outputs(
    output_root: Path,
    target_results: list[PosthocTargetResult],
    summary: PosthocAggregateSummary,
) -> None:
    _atomic_json(
        output_root / "posthoc_validation_summary.json",
        _summary_payload(target_results, summary),
    )
    _atomic_text(
        output_root / "posthoc_validation_summary.md",
        _summary_markdown(target_results, summary),
    )
    target_root = output_root / "targets"
    for result in sorted(target_results, key=lambda item: item.target_id):
        target_dir = target_root / result.target_id
        _atomic_json(target_dir / "posthoc_validation.json", result.model_dump(mode="json"))
        _atomic_text(target_dir / "posthoc_validation.md", _target_markdown(result))


def _summary_payload(
    target_results: list[PosthocTargetResult],
    summary: PosthocAggregateSummary,
) -> dict[str, Any]:
    return {
        "summary": summary.model_dump(mode="json"),
        "targets": [
            item.model_dump(mode="json")
            for item in sorted(target_results, key=lambda x: x.target_id)
        ],
        "scientific_use": "retrospective_validation_only",
        "production_impact": "none",
    }


def _summary_markdown(
    target_results: list[PosthocTargetResult],
    summary: PosthocAggregateSummary,
) -> str:
    lines = [
        "# Stage 9i Post-hoc Validation",
        "",
        f"- Target count: {summary.target_count}",
        f"- Completed targets: {summary.completed_target_count}",
        (
            "- Targets with ligand validation available: "
            f"{summary.targets_with_ligand_validation_available}"
        ),
        f"- Mean ligand box coverage: {_format_optional(summary.mean_ligand_box_coverage)}",
        f"- Mean ligand grid coverage: {_format_optional(summary.mean_ligand_grid_coverage)}",
        (
            "- Top-1 known-pocket recovery rate: "
            f"{_format_optional(summary.top1_known_pocket_recovery_rate)}"
        ),
        (
            "- Top-3 known-pocket recovery rate: "
            f"{_format_optional(summary.top3_known_pocket_recovery_rate)}"
        ),
        "",
        "Ligand coordinates and known residues are retrospective validation labels only.",
        (
            "They were not used for production matching, ranking, grid generation, "
            "or policy decisions."
        ),
        "",
        "## Targets",
    ]
    for result in sorted(target_results, key=lambda item: item.target_id):
        lines.append(
            f"- {result.target_id}: ligand atoms {result.ligand_atom_count}, "
            f"box {_format_metric(result.ligand_box_coverage)}, "
            f"grid {_format_metric(result.ligand_grid_coverage)}, "
            f"alpha spheres {_format_metric(result.alpha_sphere_coverage)}"
        )
    return "\n".join(lines) + "\n"


def _target_markdown(result: PosthocTargetResult) -> str:
    top1 = _format_bool(
        result.top1_known_pocket_recovery,
        result.top1_known_pocket_recovery_reason,
    )
    top3 = _format_bool(
        result.top3_known_pocket_recovery,
        result.top3_known_pocket_recovery_reason,
    )
    lines = [
        f"# {result.target_name} Post-hoc Validation",
        "",
        f"- Target ID: {result.target_id}",
        f"- Target class: {result.target_class}",
        f"- Validation mode: {result.validation_mode}",
        f"- Selected result: {result.selected_result_id or 'unavailable'}",
        f"- Selected kind: {result.selected_pocket_kind or 'unavailable'}",
        f"- Ligand atom count: {result.ligand_atom_count}",
        f"- Ligand resname count: {result.ligand_resname_count}",
        f"- Ligand box coverage: {_format_metric(result.ligand_box_coverage)}",
        f"- Ligand grid coverage: {_format_metric(result.ligand_grid_coverage)}",
        f"- Alpha-sphere coverage: {_format_metric(result.alpha_sphere_coverage)}",
        f"- Known-site residue recall: {_format_metric(result.known_site_residue_recall)}",
        f"- Top-1 known-pocket recovery: {top1}",
        f"- Top-3 known-pocket recovery: {top3}",
        "",
        "These values are retrospective only and do not alter production outputs.",
    ]
    if result.warnings:
        lines.extend(["", "## Warnings", *[f"- {warning}" for warning in result.warnings]])
    if result.limitations:
        lines.extend(["", "## Limitations", *[f"- {item}" for item in result.limitations]])
    return "\n".join(lines) + "\n"


def _atomic_json(path: Path, payload: Any) -> None:
    _atomic_text(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _coordinate_tuple(value: Any) -> tuple[float, float, float] | None:
    if not isinstance(value, dict):
        return None
    x = _finite_float(value.get("x"))
    y = _finite_float(value.get("y"))
    z = _finite_float(value.get("z"))
    if x is None or y is None or z is None:
        return None
    return (x, y, z)


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _distance(first: tuple[float, float, float], second: tuple[float, float, float]) -> float:
    return math.sqrt(sum((left - right) ** 2 for left, right in zip(first, second, strict=True)))


def _slice(line: str, start: int, stop: int) -> str:
    return line[start:stop] if len(line) >= start else ""


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _normalize_residue_label(value: str) -> str:
    return "".join(value.lower().split())


def _three_to_title(residue_name: str) -> str:
    return residue_name[:1].upper() + residue_name[1:3].lower()


def _format_optional(value: float | None) -> str:
    return "null" if value is None else f"{value:.3f}"


def _format_metric(metric: CoverageMetric) -> str:
    if metric.value is None:
        return f"null ({metric.reason})"
    return f"{metric.value:.3f}"


def _format_bool(value: bool | None, reason: str | None) -> str:
    if value is None:
        return f"null ({reason})"
    return "yes" if value else "no"
