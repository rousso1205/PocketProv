"""Stage 20 post-hoc ligand validation for the Alzheimer's-8 benchmark.

This module is evaluation-only. It reads frozen Stage 8 outputs, Stage 19
policy benchmark summaries, and target-local validation references. Ligand and
known-pocket labels are retrospective validation data only; they must not feed
back into matching, ranking, grid generation, policy decisions, or Stage 8
artifacts.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from pocket_platform.evaluation.alzheimers_benchmark_models import (
    AlzheimerBenchmarkManifest,
    AlzheimerTargetMetadata,
)
from pocket_platform.evaluation.alzheimers_benchmark_readiness import (
    AlzheimerBenchmarkReadinessError,
    load_alzheimers_manifest,
    load_target_metadata,
)

POSTHOC_ONLY = "post_hoc_only"
PRODUCTION_EXCLUSION = "must_not_influence_matching_ranking_or_grid_generation"
SUPPORTED_REFERENCE_TYPES = {"ligand_and_residue_set"}
STAGE20_OUTPUT_FILES: tuple[str, ...] = (
    "posthoc_validation_summary.json",
    "posthoc_validation_summary.md",
)


class AlzheimerPosthocValidationError(RuntimeError):
    """Raised when Stage 20 cannot complete as an evaluation step."""


class LigandCopyReference(BaseModel):
    """One expected retrospective ligand copy in a local PDB file."""

    resname: str = Field(min_length=1)
    chain_id: str = Field(min_length=1, max_length=4)
    residue_number: int
    insertion_code: str | None = None

    @model_validator(mode="after")
    def normalize_fields(self) -> LigandCopyReference:
        """Normalize residue identifiers for deterministic comparison."""

        self.resname = self.resname.strip().upper()
        self.chain_id = self.chain_id.strip()
        if self.insertion_code is not None:
            stripped = self.insertion_code.strip()
            self.insertion_code = stripped or None
        return self


class ValidationReference(BaseModel):
    """Target-local Stage 20 retrospective validation reference."""

    target_id: str = Field(min_length=1)
    validation_status: Literal["prepared", "prepared_but_not_evaluable"]
    validation_mode: Literal["post_hoc_only"]
    reference_type: str = "ligand_and_residue_set"
    known_ligand_resnames: list[str] = Field(min_length=1)
    ligand_copies: list[LigandCopyReference] = Field(min_length=1)
    excluded_hetero_resnames: list[str] = Field(default_factory=list)
    known_site_residues: list[str] = Field(default_factory=list)
    scientific_use: Literal["post_hoc_validation_only"]
    production_exclusion: Literal["must_not_influence_matching_ranking_or_grid_generation"]
    notes: str | None = None

    @model_validator(mode="after")
    def validate_reference_contract(self) -> ValidationReference:
        """Enforce post-hoc-only semantics and deterministic identifiers."""

        if self.reference_type not in SUPPORTED_REFERENCE_TYPES:
            msg = f"unsupported validation reference_type: {self.reference_type}"
            raise ValueError(msg)
        self.known_ligand_resnames = sorted(
            {name.strip().upper() for name in self.known_ligand_resnames if name.strip()}
        )
        self.excluded_hetero_resnames = sorted(
            {name.strip().upper() for name in self.excluded_hetero_resnames if name.strip()}
        )
        if not self.known_ligand_resnames:
            raise ValueError("known_ligand_resnames must contain at least one value")
        for copy in self.ligand_copies:
            if copy.resname not in self.known_ligand_resnames:
                raise ValueError("ligand copy resname must be listed in known_ligand_resnames")
        invalid_residues = [
            item for item in self.known_site_residues if not _valid_residue_notation(item)
        ]
        if invalid_residues:
            raise ValueError("known_site_residues contains invalid entries")
        return self


class LigandAtom(BaseModel):
    """One atom from a referenced validation ligand copy."""

    atom_name: str
    resname: str
    chain_id: str
    residue_number: int
    insertion_code: str | None = None
    x: float
    y: float
    z: float
    element: str | None = None


class CoverageMetric(BaseModel):
    """Nullable retrospective metric with an explicit missing reason."""

    value: float | None = Field(default=None, ge=0.0, le=1.0)
    reason: str | None = None

    @model_validator(mode="after")
    def require_reason_for_null(self) -> CoverageMetric:
        """Make null different from numerical zero."""

        if self.value is None and not self.reason:
            raise ValueError("missing metric requires a reason")
        if self.value is not None and self.reason is not None:
            raise ValueError("available metric must not include a missing reason")
        return self


class LigandReferencePreflight(BaseModel):
    """Preflight result for one target's retrospective ligand reference."""

    target_id: str
    status: Literal["pass", "fail"]
    structure_path: str
    validation_reference_path: str
    configured_ligand_copies: list[LigandCopyReference]
    found_ligand_copies: list[LigandCopyReference] = Field(default_factory=list)
    missing_ligand_copies: list[LigandCopyReference] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class AlzheimerPosthocTargetResult(BaseModel):
    """Per-target Stage 20 retrospective validation result."""

    target_id: str
    target_name: str | None = None
    protein_class: str | None = None
    validation_status: str
    evaluation_status: Literal["evaluated", "prepared_but_not_evaluable", "failed_preflight"]
    stage8_usable: bool
    selected_result_id: str | None = None
    selected_pocket_kind: str | None = None
    ligand_atom_count: int = Field(ge=0)
    ligand_copy_count: int = Field(ge=0)
    ligand_box_coverage: CoverageMetric
    ligand_grid_coverage: CoverageMetric
    alpha_sphere_coverage: CoverageMetric
    known_site_residue_recall: CoverageMetric
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    preflight: LigandReferencePreflight


class AlzheimerPosthocSummary(BaseModel):
    """Aggregate Stage 20 summary."""

    benchmark_name: str
    target_count: int
    preflight_passed_count: int
    evaluated_target_count: int
    prepared_but_not_evaluable_count: int
    failed_preflight_count: int
    targets_with_ligand_atoms: int
    mean_ligand_box_coverage: float | None = None
    mean_ligand_grid_coverage: float | None = None
    mean_alpha_sphere_coverage: float | None = None
    warnings: list[str] = Field(default_factory=list)


class AlzheimerPosthocRunResult(BaseModel):
    """Complete Stage 20 run result."""

    output_directory: Path
    technical_success: bool
    summary: AlzheimerPosthocSummary
    target_results: list[AlzheimerPosthocTargetResult]


def run_alzheimers_posthoc_validation(
    *,
    benchmark_root: Path,
    stage19_dir: Path,
    output_dir: Path,
    overwrite: bool = False,
) -> AlzheimerPosthocRunResult:
    """Run Stage 20 retrospective validation over Alzheimer’s-8 frozen outputs."""

    manifest = _load_manifest(benchmark_root)
    if not stage19_dir.exists():
        raise AlzheimerPosthocValidationError(f"Stage 19 directory is missing: {stage19_dir}")
    stage19_summary = _load_stage19_target_summary(stage19_dir)
    _prepare_output_directory(output_dir, overwrite)

    target_results = [
        _evaluate_target(
            benchmark_root=benchmark_root,
            target_id=target_id,
            stage19_summary=stage19_summary,
        )
        for target_id in sorted(manifest.target_ids)
    ]
    summary = _aggregate(manifest, target_results)
    _write_outputs(output_dir, summary, target_results)
    return AlzheimerPosthocRunResult(
        output_directory=output_dir,
        technical_success=all(item.preflight.status == "pass" for item in target_results),
        summary=summary,
        target_results=target_results,
    )


def preflight_validation_reference(
    *,
    target_root: Path,
    metadata: AlzheimerTargetMetadata,
) -> tuple[ValidationReference, LigandReferencePreflight, list[LigandAtom]]:
    """Validate one target-local Stage 20 ligand reference against its PDB."""

    reference_path = target_root / "validation" / "validation_reference.json"
    reference = _load_validation_reference(reference_path)
    if reference.target_id != metadata.target_id:
        raise AlzheimerPosthocValidationError(
            f"validation reference target_id does not match metadata: {metadata.target_id}"
        )
    structure_path = _single_structure_file(target_root / "structure")
    all_ligand_atoms = _extract_referenced_ligand_atoms(structure_path, reference)
    found = _found_ligand_copies(all_ligand_atoms, reference.ligand_copies)
    missing = [
        copy
        for copy in reference.ligand_copies
        if _copy_key(copy) not in {_copy_key(item) for item in found}
    ]
    errors = [f"missing_ligand_copy:{_copy_label(copy)}" for copy in missing]
    preflight = LigandReferencePreflight(
        target_id=metadata.target_id,
        status="fail" if errors else "pass",
        structure_path=_relative_target_path(structure_path, target_root),
        validation_reference_path=_relative_target_path(reference_path, target_root),
        configured_ligand_copies=reference.ligand_copies,
        found_ligand_copies=found,
        missing_ligand_copies=missing,
        warnings=_preflight_warnings(reference),
        errors=errors,
    )
    return reference, preflight, all_ligand_atoms


def _evaluate_target(
    *,
    benchmark_root: Path,
    target_id: str,
    stage19_summary: dict[str, dict[str, Any]],
) -> AlzheimerPosthocTargetResult:
    target_root = benchmark_root / "targets" / target_id
    metadata = _load_target_metadata(target_root / "metadata" / "target.json")
    reference, preflight, ligand_atoms = preflight_validation_reference(
        target_root=target_root,
        metadata=metadata,
    )
    stage19_target = stage19_summary.get(target_id, {})
    stage8_usable = bool(stage19_target.get("stage8_usable"))
    selected_result_id = _optional_str(stage19_target.get("selected_result_id"))
    stage8_dir = target_root / "stage8"
    metrics = _read_json_optional(stage8_dir / "stage8_metrics.json")

    if preflight.status == "fail":
        return _target_result(
            metadata=metadata,
            reference=reference,
            preflight=preflight,
            evaluation_status="failed_preflight",
            stage8_usable=stage8_usable,
            selected_result_id=selected_result_id,
            selected_kind=_optional_str(metrics.get("selected_pocket_kind")),
            ligand_atoms=[],
            grid_points=[],
            alpha_spheres=[],
            observed_residues=set(),
            missing_reason="validation_reference_preflight_failed",
        )

    if reference.validation_status == "prepared_but_not_evaluable" or not stage8_usable:
        return _target_result(
            metadata=metadata,
            reference=reference,
            preflight=preflight,
            evaluation_status="prepared_but_not_evaluable",
            stage8_usable=stage8_usable,
            selected_result_id=selected_result_id,
            selected_kind=_optional_str(metrics.get("selected_pocket_kind")),
            ligand_atoms=ligand_atoms,
            grid_points=[],
            alpha_spheres=[],
            observed_residues=set(),
            missing_reason="stage8_evidence_not_usable",
        )

    pipeline_state = _read_json(stage8_dir / "pipeline_state.json", "pipeline_state")
    complete_report = _read_json_optional(stage8_dir / "complete_report.json")
    grid_points = _selected_grid_points(complete_report, selected_result_id)
    alpha_spheres = _selected_alpha_spheres(pipeline_state, selected_result_id)
    observed_residues = _observed_literature_residues(metrics, pipeline_state)
    return _target_result(
        metadata=metadata,
        reference=reference,
        preflight=preflight,
        evaluation_status="evaluated",
        stage8_usable=stage8_usable,
        selected_result_id=selected_result_id,
        selected_kind=_optional_str(metrics.get("selected_pocket_kind")),
        ligand_atoms=ligand_atoms,
        grid_points=grid_points,
        alpha_spheres=alpha_spheres,
        observed_residues=observed_residues,
        missing_reason=None,
    )


def _target_result(
    *,
    metadata: AlzheimerTargetMetadata,
    reference: ValidationReference,
    preflight: LigandReferencePreflight,
    evaluation_status: Literal["evaluated", "prepared_but_not_evaluable", "failed_preflight"],
    stage8_usable: bool,
    selected_result_id: str | None,
    selected_kind: str | None,
    ligand_atoms: list[LigandAtom],
    grid_points: list[tuple[float, float, float]],
    alpha_spheres: list[tuple[float, float, float, float]],
    observed_residues: set[str],
    missing_reason: str | None,
) -> AlzheimerPosthocTargetResult:
    warnings = ["retrospective_only_not_used_for_production_decisions"]
    if evaluation_status == "prepared_but_not_evaluable":
        warnings.append("target_prepared_but_not_evaluable")
    if missing_reason:
        warnings.append(missing_reason)
    if not grid_points and evaluation_status == "evaluated":
        warnings.append("selected_grid_points_unavailable")
    if not alpha_spheres and evaluation_status == "evaluated":
        warnings.append("selected_alpha_spheres_unavailable")
    return AlzheimerPosthocTargetResult(
        target_id=metadata.target_id,
        target_name=metadata.target_name,
        protein_class=metadata.protein_class,
        validation_status=reference.validation_status,
        evaluation_status=evaluation_status,
        stage8_usable=stage8_usable,
        selected_result_id=selected_result_id,
        selected_pocket_kind=selected_kind,
        ligand_atom_count=len(ligand_atoms),
        ligand_copy_count=len({_atom_copy_key(atom) for atom in ligand_atoms}),
        ligand_box_coverage=_ligand_box_coverage(ligand_atoms, grid_points, missing_reason),
        ligand_grid_coverage=_ligand_grid_coverage(ligand_atoms, grid_points, missing_reason),
        alpha_sphere_coverage=_alpha_sphere_coverage(ligand_atoms, alpha_spheres, missing_reason),
        known_site_residue_recall=_known_site_residue_recall(
            known_site_residues=reference.known_site_residues,
            observed_residues=observed_residues,
            missing_reason=missing_reason,
        ),
        warnings=sorted(set(warnings + preflight.warnings)),
        limitations=[
            "post_hoc_validation_only",
            "ligand_coordinates_do_not_influence_matching_ranking_or_grid_generation",
            "stage19_policy_outputs_are_read_only",
        ],
        preflight=preflight,
    )


def _load_validation_reference(path: Path) -> ValidationReference:
    payload = _read_json(path, "validation_reference")
    try:
        return ValidationReference.model_validate(payload)
    except ValidationError as error:
        raise AlzheimerPosthocValidationError(
            f"validation reference schema failed for {path}: {error}"
        ) from error


def _single_structure_file(directory: Path) -> Path:
    if not directory.exists():
        raise AlzheimerPosthocValidationError(f"structure directory is missing: {directory}")
    matches = sorted(
        path for path in directory.iterdir() if path.suffix.lower() in {".pdb", ".cif", ".mmcif"}
    )
    if not matches:
        raise AlzheimerPosthocValidationError(f"target structure file is missing: {directory}")
    if len(matches) > 1:
        raise AlzheimerPosthocValidationError(f"multiple structure files found: {directory}")
    return matches[0]


def _extract_referenced_ligand_atoms(
    structure_path: Path,
    reference: ValidationReference,
) -> list[LigandAtom]:
    wanted = {_copy_key(copy) for copy in reference.ligand_copies}
    excluded = set(reference.excluded_hetero_resnames)
    atoms: list[LigandAtom] = []
    try:
        lines = structure_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        raise AlzheimerPosthocValidationError("could not read structure file") from error
    for line in lines:
        if not line.startswith("HETATM"):
            continue
        atom = _ligand_atom_from_pdb_line(line)
        if atom.resname in excluded:
            continue
        if _atom_copy_key(atom) in wanted:
            atoms.append(atom)
    return sorted(
        atoms,
        key=lambda item: (
            item.resname,
            item.chain_id,
            item.residue_number,
            item.insertion_code or "",
            item.atom_name,
            item.x,
            item.y,
            item.z,
        ),
    )


def _ligand_atom_from_pdb_line(line: str) -> LigandAtom:
    try:
        return LigandAtom(
            atom_name=_slice(line, 12, 16).strip(),
            resname=_slice(line, 17, 20).strip().upper(),
            chain_id=_slice(line, 21, 22).strip(),
            residue_number=int(_slice(line, 22, 26).strip()),
            insertion_code=_slice(line, 26, 27).strip() or None,
            x=float(_slice(line, 30, 38).strip()),
            y=float(_slice(line, 38, 46).strip()),
            z=float(_slice(line, 46, 54).strip()),
            element=_slice(line, 76, 78).strip() or None,
        )
    except ValueError as error:
        raise AlzheimerPosthocValidationError("malformed HETATM coordinate record") from error


def _found_ligand_copies(
    atoms: list[LigandAtom],
    configured: list[LigandCopyReference],
) -> list[LigandCopyReference]:
    found_keys = {_atom_copy_key(atom) for atom in atoms}
    return [copy for copy in configured if _copy_key(copy) in found_keys]


def _preflight_warnings(reference: ValidationReference) -> list[str]:
    warnings = ["validation_reference_is_post_hoc_only"]
    if reference.validation_status == "prepared_but_not_evaluable":
        warnings.append("target_marked_prepared_but_not_evaluable")
    return warnings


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
            coord = _coordinate_tuple(point.get("coordinate"))
            if coord is not None:
                points.append(coord)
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
        spheres: list[tuple[float, float, float, float]] = []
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
    if isinstance(posthoc, dict) and isinstance(posthoc.get("expected_residues"), list):
        residues.update(str(item) for item in posthoc["expected_residues"] if isinstance(item, str))
    for result in pipeline_state.get("match_results") or []:
        if not isinstance(result, dict):
            continue
        contacts = result.get("contacts")
        if not isinstance(contacts, list):
            continue
        for contact in contacts:
            label = _label_from_contact(contact)
            if label is not None:
                residues.add(label)
    return residues


def _label_from_contact(contact: Any) -> str | None:
    if not isinstance(contact, dict) or not isinstance(contact.get("residue"), dict):
        return None
    residue = contact["residue"]
    residue_name = residue.get("residue_name")
    residue_number = residue.get("residue_number")
    if not isinstance(residue_name, str) or not isinstance(residue_number, int):
        return None
    return f"{residue_name[:1].upper()}{residue_name[1:3].lower()}{residue_number}"


def _ligand_box_coverage(
    atoms: list[LigandAtom],
    grid_points: list[tuple[float, float, float]],
    missing_reason: str | None,
) -> CoverageMetric:
    if not atoms:
        return CoverageMetric(value=None, reason="known_ligand_atoms_not_found")
    if missing_reason:
        return CoverageMetric(value=None, reason=missing_reason)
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
    missing_reason: str | None,
) -> CoverageMetric:
    if not atoms:
        return CoverageMetric(value=None, reason="known_ligand_atoms_not_found")
    if missing_reason:
        return CoverageMetric(value=None, reason=missing_reason)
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
    missing_reason: str | None,
) -> CoverageMetric:
    if not atoms:
        return CoverageMetric(value=None, reason="known_ligand_atoms_not_found")
    if missing_reason:
        return CoverageMetric(value=None, reason=missing_reason)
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


def _known_site_residue_recall(
    *,
    known_site_residues: list[str],
    observed_residues: set[str],
    missing_reason: str | None,
) -> CoverageMetric:
    if not known_site_residues:
        return CoverageMetric(value=None, reason="known_site_residues_not_supplied")
    if missing_reason:
        return CoverageMetric(value=None, reason=missing_reason)
    normalized_observed = {_normalize_residue_label(item) for item in observed_residues}
    normalized_known = [_normalize_residue_label(item) for item in known_site_residues]
    matched = sum(1 for item in normalized_known if item in normalized_observed)
    return CoverageMetric(value=matched / len(normalized_known))


def _aggregate(
    manifest: AlzheimerBenchmarkManifest,
    results: list[AlzheimerPosthocTargetResult],
) -> AlzheimerPosthocSummary:
    return AlzheimerPosthocSummary(
        benchmark_name=manifest.benchmark_name,
        target_count=len(results),
        preflight_passed_count=sum(1 for item in results if item.preflight.status == "pass"),
        evaluated_target_count=sum(1 for item in results if item.evaluation_status == "evaluated"),
        prepared_but_not_evaluable_count=sum(
            1 for item in results if item.evaluation_status == "prepared_but_not_evaluable"
        ),
        failed_preflight_count=sum(
            1 for item in results if item.evaluation_status == "failed_preflight"
        ),
        targets_with_ligand_atoms=sum(1 for item in results if item.ligand_atom_count > 0),
        mean_ligand_box_coverage=_mean_metric(item.ligand_box_coverage for item in results),
        mean_ligand_grid_coverage=_mean_metric(item.ligand_grid_coverage for item in results),
        mean_alpha_sphere_coverage=_mean_metric(item.alpha_sphere_coverage for item in results),
        warnings=[
            "post_hoc_metrics_are_not_production_inputs",
            "null_values_mean_missing_or_unavailable_not_zero",
        ],
    )


def _write_outputs(
    output_dir: Path,
    summary: AlzheimerPosthocSummary,
    target_results: list[AlzheimerPosthocTargetResult],
) -> None:
    payload = {
        "summary": summary.model_dump(mode="json"),
        "targets": [
            result.model_dump(mode="json")
            for result in sorted(target_results, key=lambda item: item.target_id)
        ],
        "scientific_use": "retrospective_validation_only",
        "production_impact": "none",
    }
    _atomic_json(output_dir / "posthoc_validation_summary.json", payload)
    _atomic_text(
        output_dir / "posthoc_validation_summary.md",
        _summary_markdown(summary, target_results),
    )
    for result in sorted(target_results, key=lambda item: item.target_id):
        target_dir = output_dir / "targets" / result.target_id
        _atomic_json(target_dir / "posthoc_validation.json", result.model_dump(mode="json"))
        _atomic_text(target_dir / "posthoc_validation.md", _target_markdown(result))


def _summary_markdown(
    summary: AlzheimerPosthocSummary,
    target_results: list[AlzheimerPosthocTargetResult],
) -> str:
    lines = [
        "# Stage 20 Alzheimer’s-8 Post-hoc Validation",
        "",
        f"- Benchmark: {summary.benchmark_name}",
        f"- Targets: {summary.target_count}",
        f"- Preflight passed: {summary.preflight_passed_count}",
        f"- Evaluated targets: {summary.evaluated_target_count}",
        f"- Prepared but not evaluable: {summary.prepared_but_not_evaluable_count}",
        f"- Failed preflight: {summary.failed_preflight_count}",
        f"- Targets with ligand atoms: {summary.targets_with_ligand_atoms}",
        f"- Mean ligand box coverage: {_format_optional(summary.mean_ligand_box_coverage)}",
        f"- Mean ligand grid coverage: {_format_optional(summary.mean_ligand_grid_coverage)}",
        f"- Mean alpha-sphere coverage: {_format_optional(summary.mean_alpha_sphere_coverage)}",
        "",
        "Ligand coordinates and known residues are retrospective validation labels only.",
        "They were not used for Stage 8 matching, ranking, grid generation, or Stage 19 policies.",
        "",
        "## Targets",
        "",
        "| Target | Preflight | Status | Stage 8 usable | Ligand atoms | Box | "
        "Grid | Alpha | Known residues |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for result in sorted(target_results, key=lambda item: item.target_id):
        lines.append(
            f"| {result.target_id} | {result.preflight.status} | "
            f"{result.evaluation_status} | {_yes_no(result.stage8_usable)} | "
            f"{result.ligand_atom_count} | {_format_metric(result.ligand_box_coverage)} | "
            f"{_format_metric(result.ligand_grid_coverage)} | "
            f"{_format_metric(result.alpha_sphere_coverage)} | "
            f"{_format_metric(result.known_site_residue_recall)} |"
        )
    return "\n".join(lines) + "\n"


def _target_markdown(result: AlzheimerPosthocTargetResult) -> str:
    lines = [
        f"# {result.target_id} Post-hoc Validation",
        "",
        f"- Target name: {result.target_name or 'unknown'}",
        f"- Validation status: {result.validation_status}",
        f"- Evaluation status: {result.evaluation_status}",
        f"- Stage 8 usable: {_yes_no(result.stage8_usable)}",
        f"- Selected result: {result.selected_result_id or 'unavailable'}",
        f"- Selected kind: {result.selected_pocket_kind or 'unavailable'}",
        f"- Ligand atom count: {result.ligand_atom_count}",
        f"- Ligand copy count: {result.ligand_copy_count}",
        f"- Ligand box coverage: {_format_metric(result.ligand_box_coverage)}",
        f"- Ligand grid coverage: {_format_metric(result.ligand_grid_coverage)}",
        f"- Alpha-sphere coverage: {_format_metric(result.alpha_sphere_coverage)}",
        f"- Known-site residue recall: {_format_metric(result.known_site_residue_recall)}",
        "",
        "These values are retrospective only and do not alter production outputs.",
    ]
    if result.preflight.errors:
        lines.extend(
            ["", "## Preflight Errors", *[f"- {item}" for item in result.preflight.errors]]
        )
    if result.warnings:
        lines.extend(["", "## Warnings", *[f"- {item}" for item in result.warnings]])
    if result.limitations:
        lines.extend(["", "## Limitations", *[f"- {item}" for item in result.limitations]])
    return "\n".join(lines) + "\n"


def _load_manifest(benchmark_root: Path) -> AlzheimerBenchmarkManifest:
    try:
        return load_alzheimers_manifest(benchmark_root / "manifest.json")
    except AlzheimerBenchmarkReadinessError as error:
        raise AlzheimerPosthocValidationError(str(error)) from error


def _load_target_metadata(path: Path) -> AlzheimerTargetMetadata:
    try:
        return load_target_metadata(path)
    except AlzheimerBenchmarkReadinessError as error:
        raise AlzheimerPosthocValidationError(str(error)) from error


def _load_stage19_target_summary(stage19_dir: Path) -> dict[str, dict[str, Any]]:
    payload = _read_json(
        stage19_dir / "target_policy_summary.json",
        "stage19_target_policy_summary",
    )
    targets = payload.get("targets")
    if not isinstance(targets, list):
        raise AlzheimerPosthocValidationError("Stage 19 target summary is missing targets")
    summary: dict[str, dict[str, Any]] = {}
    for item in targets:
        if not isinstance(item, dict) or not isinstance(item.get("target_id"), str):
            raise AlzheimerPosthocValidationError(
                "Stage 19 target summary contains malformed target"
            )
        summary[item["target_id"]] = item
    return summary


def _prepare_output_directory(output_dir: Path, overwrite: bool) -> None:
    if output_dir.exists():
        if not overwrite:
            raise AlzheimerPosthocValidationError(f"output directory already exists: {output_dir}")
        for filename in STAGE20_OUTPUT_FILES:
            path = output_dir / filename
            if path.exists():
                path.unlink()
        target_dir = output_dir / "targets"
        if target_dir.exists():
            for child in target_dir.iterdir():
                if child.is_dir():
                    for filename in ("posthoc_validation.json", "posthoc_validation.md"):
                        path = child / filename
                        if path.exists():
                            path.unlink()
                    if not any(child.iterdir()):
                        child.rmdir()
            if not any(target_dir.iterdir()):
                target_dir.rmdir()
        output_dir.mkdir(parents=True, exist_ok=True)
    else:
        output_dir.mkdir(parents=True)


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise AlzheimerPosthocValidationError(f"could not read {label}: {path}") from error
    except json.JSONDecodeError as error:
        raise AlzheimerPosthocValidationError(f"{label} is not valid JSON: {path}") from error
    if not isinstance(payload, dict):
        raise AlzheimerPosthocValidationError(f"{label} must contain a JSON object: {path}")
    return payload


def _read_json_optional(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return _read_json(path, path.name)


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


def _valid_residue_notation(value: str) -> bool:
    stripped = value.strip()
    if not stripped:
        return False
    letters = "".join(char for char in stripped if char.isalpha())
    digits = "".join(char for char in stripped if char.isdigit())
    return len(letters) >= 1 and len(digits) >= 1


def _copy_key(copy: LigandCopyReference) -> tuple[str, str, int, str]:
    return (copy.resname, copy.chain_id, copy.residue_number, copy.insertion_code or "")


def _atom_copy_key(atom: LigandAtom) -> tuple[str, str, int, str]:
    return (atom.resname, atom.chain_id, atom.residue_number, atom.insertion_code or "")


def _copy_label(copy: LigandCopyReference) -> str:
    insertion = copy.insertion_code or ""
    return f"{copy.resname}:{copy.chain_id}:{copy.residue_number}{insertion}"


def _relative_target_path(path: Path, target_root: Path) -> str:
    try:
        return path.relative_to(target_root).as_posix()
    except ValueError:
        return path.name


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


def _slice(line: str, start: int, stop: int) -> str:
    return line[start:stop] if len(line) >= start else ""


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _normalize_residue_label(value: str) -> str:
    return "".join(value.lower().split())


def _mean_metric(metrics: Any) -> float | None:
    values = [
        metric.value
        for metric in metrics
        if isinstance(metric, CoverageMetric) and metric.value is not None
    ]
    return sum(values) / len(values) if values else None


def _format_optional(value: float | None) -> str:
    return "null" if value is None else f"{value:.3f}"


def _format_metric(metric: CoverageMetric) -> str:
    if metric.value is None:
        return f"null ({metric.reason})"
    return f"{metric.value:.3f}"


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"
