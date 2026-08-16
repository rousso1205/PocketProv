"""Retrospective structural validation for isolated publication case studies.

This layer introduces crystallographic ligand and known-site reference labels
only after literature extraction, mapping, Fpocket detection, matching, ranking,
and grid generation are complete. It is evaluation-only and verifies that the
fixed upstream artifacts are unchanged before and after validation.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig
from pocket_platform.validation.case_study_fpocket import PublicationFpocketCandidate
from pocket_platform.validation.case_study_mapping import PublicationResidueMapping
from pocket_platform.validation.case_study_matching import (
    EvidenceGeometryMetric,
    StructureResidueKey,
)
from pocket_platform.validation.case_study_ranking import RankingSummary, RankingTableRow

REFERENCE_TYPES = {"ligand_and_known_site"}
UPSTREAM_PATTERNS = {
    "fpocket_candidates": "fpocket/fpocket_candidates.json",
    "fpocket_residues": "fpocket/pocket_residues.csv",
    "evidence_matching": "matching/evidence_geometry_metrics.json",
    "ranking_summary": "ranking/ranking_summary.json",
    "ranking_table": "ranking/ranking_table.json",
    "grid_summary": "grid/grid_summary.json",
    "grid_points": "grid/grid_points.json",
    "docking_box": "grid/docking_box.json",
}

CandidateBestStatus = Literal["identified", "unavailable", "ambiguous_tie"]


class CaseStudyRetrospectiveValidationError(RuntimeError):
    """Raised when case-study retrospective validation cannot complete."""


class ValidationLigandReference(BaseModel):
    """Exact crystallographic ligand copy used for post-hoc validation."""

    residue_name: str = Field(min_length=1)
    chain_id: str = Field(min_length=1, max_length=4)
    residue_number: int
    insertion_code: str | None = None

    @model_validator(mode="after")
    def normalize_identifier(self) -> ValidationLigandReference:
        """Normalize deterministic ligand identity fields."""

        self.residue_name = self.residue_name.strip().upper()
        self.chain_id = self.chain_id.strip()
        if self.insertion_code is not None:
            stripped = self.insertion_code.strip()
            self.insertion_code = stripped or None
        return self


class KnownSiteResidueReference(BaseModel):
    """Optional independently curated known binding-site residue."""

    residue_name: str = Field(min_length=1)
    residue_number: int
    chain_id: str | None = None
    insertion_code: str | None = None
    provenance: str = Field(min_length=1)

    @model_validator(mode="after")
    def normalize_identifier(self) -> KnownSiteResidueReference:
        """Normalize residue identity fields for chain-sensitive comparison."""

        self.residue_name = self.residue_name.strip().upper()
        if self.chain_id is not None:
            stripped = self.chain_id.strip()
            self.chain_id = stripped or None
        if self.insertion_code is not None:
            stripped = self.insertion_code.strip()
            self.insertion_code = stripped or None
        return self


class CaseStudyValidationReference(BaseModel):
    """Post-hoc-only structural validation reference for one case study."""

    target_id: str = Field(min_length=1)
    pdb_id: str = Field(min_length=1)
    reference_type: str = "ligand_and_known_site"
    ligand: ValidationLigandReference
    known_site_residues: list[KnownSiteResidueReference] = Field(default_factory=list)
    known_site_residue_provenance: str | None = None
    post_hoc_only: Literal[True]
    scientific_use: Literal["retrospective_validation_only"] = "retrospective_validation_only"
    notes: str | None = None

    @model_validator(mode="after")
    def validate_reference_contract(self) -> CaseStudyValidationReference:
        """Reject references that could be mistaken for production inputs."""

        if self.reference_type not in REFERENCE_TYPES:
            raise ValueError(f"unsupported reference_type: {self.reference_type}")
        self.pdb_id = self.pdb_id.strip().upper()
        return self


class LigandAtom(BaseModel):
    """One atom from the referenced validation ligand."""

    atom_name: str
    residue_name: str
    chain_id: str
    residue_number: int
    insertion_code: str | None = None
    x: float
    y: float
    z: float
    element: str | None = None


class NullableFloatMetric(BaseModel):
    """Nullable scientific metric with explicit missing reason."""

    value: float | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def require_reason_for_null(self) -> NullableFloatMetric:
        """Keep missing values distinct from numerical zero."""

        if self.value is None and not self.reason:
            raise ValueError("null metric requires a reason")
        if self.value is not None and self.reason is not None:
            raise ValueError("available metric must not include a missing reason")
        return self


class LigandPocketValidation(BaseModel):
    """Retrospective correspondence between ligand atoms and selected pocket."""

    ligand_atom_count: int = Field(ge=0)
    selected_pocket_alpha_sphere_count: int = Field(ge=0)
    ligand_to_pocket_spatial_coverage: NullableFloatMetric
    selected_pocket_alpha_sphere_coverage: NullableFloatMetric
    minimum_ligand_to_alpha_sphere_distance: float | None = None
    mean_ligand_to_nearest_alpha_sphere_distance: float | None = None
    median_ligand_to_nearest_alpha_sphere_distance: float | None = None
    distance_definition: str = "nearest_alpha_sphere_surface_distance_angstrom"


class LigandGridValidation(BaseModel):
    """Retrospective correspondence between ligand atoms and frozen grid."""

    ligand_atom_count: int = Field(ge=0)
    grid_point_count: int = Field(ge=0)
    ligand_atoms_inside_grid_bounds: int = Field(ge=0)
    ligand_atoms_outside_grid_bounds: int = Field(ge=0)
    ligand_box_coverage: NullableFloatMetric
    ligand_grid_spatial_coverage: NullableFloatMetric
    minimum_ligand_to_grid_point_distance: float | None = None
    mean_ligand_to_nearest_grid_point_distance: float | None = None
    median_ligand_to_nearest_grid_point_distance: float | None = None
    grid_coverage_distance_threshold: float | None = None
    distance_definition: str = "nearest_grid_point_center_distance_angstrom"


class KnownSiteResidueResult(BaseModel):
    """Per-known-residue retrospective recovery status."""

    residue: KnownSiteResidueReference
    recovered_by_selected_pocket: bool
    represented_in_literature_evidence: bool
    represented_in_literature_pocket_intersection: bool


class KnownSiteValidation(BaseModel):
    """Known-site residue recall summaries."""

    known_site_residue_count: int = Field(ge=0)
    known_site_residues_recovered_by_selected_pocket: int = Field(ge=0)
    selected_pocket_known_site_recall: NullableFloatMetric
    known_site_residues_represented_in_literature_evidence: int = Field(ge=0)
    literature_known_site_recall: NullableFloatMetric
    known_site_residues_represented_in_literature_pocket_intersection: int = Field(ge=0)
    integrated_known_site_recall: NullableFloatMetric
    residues: list[KnownSiteResidueResult] = Field(default_factory=list)


class CandidateValidationRow(BaseModel):
    """Retrospective candidate comparison row."""

    pocket_id: str
    fpocket_native_rank: int = Field(ge=1)
    production_rank: int | None = Field(default=None, ge=1)
    evidence_jaccard: float | None = Field(default=None, ge=0.0, le=1.0)
    evidence_f1: float | None = Field(default=None, ge=0.0, le=1.0)
    retrospective_ligand_correspondence: float | None = Field(default=None, ge=0.0, le=1.0)
    ligand_correspondence_reason: str | None = None
    selected_by_production: bool


class CandidateComparisonSummary(BaseModel):
    """Candidate-level retrospective comparison summary."""

    ligand_best_candidate_status: CandidateBestStatus
    ligand_best_candidate_id: str | None = None
    ligand_best_candidate_metric: float | None = Field(default=None, ge=0.0, le=1.0)
    geometry_rank_of_ligand_best: int | None = Field(default=None, ge=1)
    production_rank_of_ligand_best: int | None = Field(default=None, ge=1)
    rank_improvement: int | None = None
    rank_improvement_definition: str = "fpocket_native_rank_minus_production_rank"
    selected_pocket_equals_ligand_best: bool | None = None
    warnings: list[str] = Field(default_factory=list)


class LeakageAuditRecord(BaseModel):
    """Checksum comparison for one frozen upstream artifact."""

    artifact_name: str
    path: str
    before_sha256: str
    after_sha256: str
    unchanged: bool


class LeakageAudit(BaseModel):
    """Machine-readable proof that Step 7-10 artifacts were not modified."""

    passed: bool
    artifacts: list[LeakageAuditRecord]
    audited_steps: list[str] = Field(
        default_factory=lambda: [
            "step7_fpocket_candidates",
            "step8_evidence_matching",
            "step9_ranking",
            "step10_grid",
        ]
    )
    production_impact: Literal["none"] = "none"


class RetrospectiveValidationSummary(BaseModel):
    """Publication-facing Step 11 validation summary."""

    target_id: str
    pdb_id: str
    selected_pocket: str | None
    ligand_identity: str
    ligand_atom_count: int = Field(ge=0)
    selected_pocket_ligand_coverage: NullableFloatMetric
    selected_pocket_alpha_sphere_coverage: NullableFloatMetric
    grid_ligand_coverage: NullableFloatMetric
    known_site_residue_recall: NullableFloatMetric
    ligand_best_candidate: str | None = None
    geometry_rank_of_ligand_best_candidate: int | None = None
    production_rank_of_ligand_best_candidate: int | None = None
    rank_improvement: int | None = None
    selected_pocket_equals_ligand_best: bool | None = None
    leakage_audit_passed: bool
    warnings: list[str] = Field(default_factory=list)


class CaseStudyRetrospectiveRunResult(BaseModel):
    """Complete isolated retrospective validation result."""

    case_study_root: Path
    validation_root: Path
    reference: CaseStudyValidationReference
    ligand_pocket_validation: LigandPocketValidation
    ligand_grid_validation: LigandGridValidation
    known_site_validation: KnownSiteValidation
    candidate_validation: list[CandidateValidationRow]
    candidate_summary: CandidateComparisonSummary
    leakage_audit: LeakageAudit
    summary: RetrospectiveValidationSummary


def run_case_study_retrospective_validation(
    *,
    config_path: Path,
    overwrite: bool = False,
) -> CaseStudyRetrospectiveRunResult:
    """Run post-hoc structural validation without altering frozen inputs."""

    config = _load_config(config_path)
    case_root = config_path.parent
    validation_root = case_root / "validation"
    _prepare_validation_outputs(validation_root, overwrite)
    before = _checksums(case_root)
    reference = _load_reference(validation_root / "validation_reference.json", config)
    structure_path = case_root / config.structure_path
    ligand_atoms = _extract_reference_ligand_atoms(structure_path, reference)
    ranking_summary = _load_ranking_summary(case_root)
    ranking_rows = _load_ranking_table(case_root)
    selected_id = ranking_summary.selected_pocket_id
    candidates = _load_candidates(case_root)
    metrics = _load_metrics(case_root)
    grid_points = _load_grid_points(case_root)
    selected_candidate = candidates.get(selected_id or "")
    selected_alpha = _load_candidate_alpha_spheres(case_root, selected_candidate)
    ligand_pocket = _ligand_pocket_validation(ligand_atoms, selected_alpha)
    ligand_grid = _ligand_grid_validation(ligand_atoms, grid_points)
    known_site = _known_site_validation(
        reference=reference,
        selected_candidate=selected_candidate,
        mappings=_load_mappings(case_root),
        selected_metric=metrics.get(selected_id or ""),
    )
    candidate_rows = _candidate_validation(
        case_root=case_root,
        candidates=candidates,
        metrics=metrics,
        ranking_rows=ranking_rows,
        ligand_atoms=ligand_atoms,
        selected_id=selected_id,
    )
    candidate_summary = _candidate_summary(candidate_rows, selected_id)
    after_pre_write = _checksums(case_root)
    if before != after_pre_write:
        raise CaseStudyRetrospectiveValidationError(
            "upstream artifact changed before validation outputs were written"
        )
    leakage = _leakage_audit(case_root, before, after_pre_write)
    summary = _summary(
        config=config,
        reference=reference,
        selected_id=selected_id,
        ligand_pocket=ligand_pocket,
        ligand_grid=ligand_grid,
        known_site=known_site,
        candidate_summary=candidate_summary,
        leakage=leakage,
    )
    _write_outputs(
        validation_root=validation_root,
        ligand_pocket=ligand_pocket,
        ligand_grid=ligand_grid,
        known_site=known_site,
        candidate_rows=candidate_rows,
        candidate_summary=candidate_summary,
        leakage=leakage,
        summary=summary,
    )
    after = _checksums(case_root)
    final_leakage = _leakage_audit(case_root, before, after)
    if not final_leakage.passed:
        _write_json(validation_root / "leakage_audit.json", final_leakage)
        raise CaseStudyRetrospectiveValidationError(
            "retrospective validation modified frozen upstream artifacts"
        )
    if final_leakage != leakage:
        _write_json(validation_root / "leakage_audit.json", final_leakage)
        leakage = final_leakage
        summary = summary.model_copy(update={"leakage_audit_passed": leakage.passed})
        _write_json(validation_root / "validation_summary.json", summary)
    return CaseStudyRetrospectiveRunResult(
        case_study_root=case_root,
        validation_root=validation_root,
        reference=reference,
        ligand_pocket_validation=ligand_pocket,
        ligand_grid_validation=ligand_grid,
        known_site_validation=known_site,
        candidate_validation=candidate_rows,
        candidate_summary=candidate_summary,
        leakage_audit=leakage,
        summary=summary,
    )


def _load_reference(path: Path, config: PublicationCaseStudyConfig) -> CaseStudyValidationReference:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        reference = CaseStudyValidationReference.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        raise CaseStudyRetrospectiveValidationError(
            "could not load post-hoc validation_reference.json"
        ) from error
    if reference.target_id != config.case_study_id:
        raise CaseStudyRetrospectiveValidationError("validation reference target_id mismatch")
    if reference.pdb_id != config.requested_pdb:
        raise CaseStudyRetrospectiveValidationError("validation reference PDB ID mismatch")
    return reference


def _extract_reference_ligand_atoms(
    structure_path: Path,
    reference: CaseStudyValidationReference,
) -> list[LigandAtom]:
    ligand = reference.ligand
    atoms: list[LigandAtom] = []
    try:
        lines = structure_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        raise CaseStudyRetrospectiveValidationError("could not read structure file") from error
    for line in lines:
        if not line.startswith("HETATM"):
            continue
        atom = _ligand_atom_from_pdb_line(line)
        if (
            atom.residue_name == ligand.residue_name
            and atom.chain_id == ligand.chain_id
            and atom.residue_number == ligand.residue_number
            and (atom.insertion_code or "") == (ligand.insertion_code or "")
        ):
            atoms.append(atom)
    return sorted(
        atoms,
        key=lambda item: (item.atom_name, item.x, item.y, item.z, item.element or ""),
    )


def _ligand_atom_from_pdb_line(line: str) -> LigandAtom:
    try:
        return LigandAtom(
            atom_name=_slice(line, 12, 16).strip(),
            residue_name=_slice(line, 17, 20).strip().upper(),
            chain_id=_slice(line, 21, 22).strip(),
            residue_number=int(_slice(line, 22, 26).strip()),
            insertion_code=_slice(line, 26, 27).strip() or None,
            x=float(_slice(line, 30, 38).strip()),
            y=float(_slice(line, 38, 46).strip()),
            z=float(_slice(line, 46, 54).strip()),
            element=_slice(line, 76, 78).strip() or None,
        )
    except ValueError as error:
        raise CaseStudyRetrospectiveValidationError("malformed HETATM coordinate") from error


def _ligand_pocket_validation(
    ligand_atoms: list[LigandAtom],
    alpha_spheres: list[tuple[str, float, float, float, float]],
) -> LigandPocketValidation:
    distances = _nearest_alpha_surface_distances(ligand_atoms, alpha_spheres)
    return LigandPocketValidation(
        ligand_atom_count=len(ligand_atoms),
        selected_pocket_alpha_sphere_count=len(alpha_spheres),
        ligand_to_pocket_spatial_coverage=_atom_alpha_coverage(ligand_atoms, alpha_spheres),
        selected_pocket_alpha_sphere_coverage=_sphere_ligand_coverage(ligand_atoms, alpha_spheres),
        minimum_ligand_to_alpha_sphere_distance=min(distances) if distances else None,
        mean_ligand_to_nearest_alpha_sphere_distance=_mean(distances),
        median_ligand_to_nearest_alpha_sphere_distance=_median(distances),
    )


def _ligand_grid_validation(
    ligand_atoms: list[LigandAtom],
    grid_points: list[tuple[float, float, float]],
) -> LigandGridValidation:
    threshold = _grid_spacing(grid_points) if grid_points else None
    nearest = _nearest_point_distances(ligand_atoms, grid_points)
    inside = _inside_box_count(ligand_atoms, grid_points)
    return LigandGridValidation(
        ligand_atom_count=len(ligand_atoms),
        grid_point_count=len(grid_points),
        ligand_atoms_inside_grid_bounds=inside,
        ligand_atoms_outside_grid_bounds=max(0, len(ligand_atoms) - inside),
        ligand_box_coverage=_box_coverage(ligand_atoms, grid_points),
        ligand_grid_spatial_coverage=_grid_coverage(ligand_atoms, grid_points, threshold),
        minimum_ligand_to_grid_point_distance=min(nearest) if nearest else None,
        mean_ligand_to_nearest_grid_point_distance=_mean(nearest),
        median_ligand_to_nearest_grid_point_distance=_median(nearest),
        grid_coverage_distance_threshold=threshold,
    )


def _known_site_validation(
    *,
    reference: CaseStudyValidationReference,
    selected_candidate: PublicationFpocketCandidate | None,
    mappings: list[PublicationResidueMapping],
    selected_metric: EvidenceGeometryMetric | None,
) -> KnownSiteValidation:
    known = reference.known_site_residues
    if not known:
        null = NullableFloatMetric(value=None, reason="known_site_residues_not_supplied")
        return KnownSiteValidation(
            known_site_residue_count=0,
            known_site_residues_recovered_by_selected_pocket=0,
            selected_pocket_known_site_recall=null,
            known_site_residues_represented_in_literature_evidence=0,
            literature_known_site_recall=null,
            known_site_residues_represented_in_literature_pocket_intersection=0,
            integrated_known_site_recall=null,
        )
    selected_residues = _candidate_residue_keys(selected_candidate)
    literature_residues = _mapped_residue_keys(mappings)
    selected_intersection_ids = set(
        selected_metric.matched_literature_residues if selected_metric else []
    )
    intersection_residues = _mapped_residue_keys(
        [mapping for mapping in mappings if mapping.unique_residue_id in selected_intersection_ids]
    )
    rows = [
        KnownSiteResidueResult(
            residue=item,
            recovered_by_selected_pocket=_known_in_keys(item, selected_residues),
            represented_in_literature_evidence=_known_in_keys(item, literature_residues),
            represented_in_literature_pocket_intersection=_known_in_keys(
                item,
                intersection_residues,
            ),
        )
        for item in known
    ]
    return KnownSiteValidation(
        known_site_residue_count=len(rows),
        known_site_residues_recovered_by_selected_pocket=sum(
            1 for row in rows if row.recovered_by_selected_pocket
        ),
        selected_pocket_known_site_recall=_recall(
            sum(1 for row in rows if row.recovered_by_selected_pocket),
            len(rows),
        ),
        known_site_residues_represented_in_literature_evidence=sum(
            1 for row in rows if row.represented_in_literature_evidence
        ),
        literature_known_site_recall=_recall(
            sum(1 for row in rows if row.represented_in_literature_evidence),
            len(rows),
        ),
        known_site_residues_represented_in_literature_pocket_intersection=sum(
            1 for row in rows if row.represented_in_literature_pocket_intersection
        ),
        integrated_known_site_recall=_recall(
            sum(1 for row in rows if row.represented_in_literature_pocket_intersection),
            len(rows),
        ),
        residues=rows,
    )


def _candidate_validation(
    *,
    case_root: Path,
    candidates: dict[str, PublicationFpocketCandidate],
    metrics: dict[str, EvidenceGeometryMetric],
    ranking_rows: dict[str, RankingTableRow],
    ligand_atoms: list[LigandAtom],
    selected_id: str | None,
) -> list[CandidateValidationRow]:
    rows: list[CandidateValidationRow] = []
    for candidate in sorted(candidates.values(), key=lambda item: item.native_fpocket_rank):
        metric = metrics.get(candidate.pocket_id)
        ranking = ranking_rows.get(candidate.pocket_id)
        alpha = _load_candidate_alpha_spheres(case_root, candidate)
        correspondence = _atom_alpha_coverage(ligand_atoms, alpha)
        rows.append(
            CandidateValidationRow(
                pocket_id=candidate.pocket_id,
                fpocket_native_rank=candidate.native_fpocket_rank,
                production_rank=ranking.final_rank if ranking else None,
                evidence_jaccard=metric.jaccard if metric else None,
                evidence_f1=metric.f1 if metric else None,
                retrospective_ligand_correspondence=correspondence.value,
                ligand_correspondence_reason=correspondence.reason,
                selected_by_production=candidate.pocket_id == selected_id,
            )
        )
    return rows


def _candidate_summary(
    rows: list[CandidateValidationRow],
    selected_id: str | None,
) -> CandidateComparisonSummary:
    available = [
        row for row in rows if row.retrospective_ligand_correspondence is not None
    ]
    if not available:
        return CandidateComparisonSummary(
            ligand_best_candidate_status="unavailable",
            warnings=["ligand_correspondence_unavailable"],
        )
    best_value = max(row.retrospective_ligand_correspondence or 0.0 for row in available)
    best = [
        row
        for row in available
        if row.retrospective_ligand_correspondence == best_value
    ]
    if len(best) != 1:
        return CandidateComparisonSummary(
            ligand_best_candidate_status="ambiguous_tie",
            ligand_best_candidate_metric=best_value,
            selected_pocket_equals_ligand_best=None,
            warnings=["ligand_best_candidate_tie"],
        )
    row = best[0]
    rank_improvement = (
        row.fpocket_native_rank - row.production_rank
        if row.production_rank is not None
        else None
    )
    return CandidateComparisonSummary(
        ligand_best_candidate_status="identified",
        ligand_best_candidate_id=row.pocket_id,
        ligand_best_candidate_metric=best_value,
        geometry_rank_of_ligand_best=row.fpocket_native_rank,
        production_rank_of_ligand_best=row.production_rank,
        rank_improvement=rank_improvement,
        selected_pocket_equals_ligand_best=row.pocket_id == selected_id,
        warnings=[] if row.production_rank is not None else ["production_rank_unavailable"],
    )


def _summary(
    *,
    config: PublicationCaseStudyConfig,
    reference: CaseStudyValidationReference,
    selected_id: str | None,
    ligand_pocket: LigandPocketValidation,
    ligand_grid: LigandGridValidation,
    known_site: KnownSiteValidation,
    candidate_summary: CandidateComparisonSummary,
    leakage: LeakageAudit,
) -> RetrospectiveValidationSummary:
    warnings = [
        "retrospective_validation_only",
        "ligand_coordinates_not_used_for_steps_1_to_10",
        *candidate_summary.warnings,
    ]
    return RetrospectiveValidationSummary(
        target_id=config.case_study_id,
        pdb_id=reference.pdb_id,
        selected_pocket=selected_id,
        ligand_identity=_ligand_identity(reference.ligand),
        ligand_atom_count=ligand_pocket.ligand_atom_count,
        selected_pocket_ligand_coverage=ligand_pocket.ligand_to_pocket_spatial_coverage,
        selected_pocket_alpha_sphere_coverage=(
            ligand_pocket.selected_pocket_alpha_sphere_coverage
        ),
        grid_ligand_coverage=ligand_grid.ligand_grid_spatial_coverage,
        known_site_residue_recall=known_site.integrated_known_site_recall,
        ligand_best_candidate=candidate_summary.ligand_best_candidate_id,
        geometry_rank_of_ligand_best_candidate=(
            candidate_summary.geometry_rank_of_ligand_best
        ),
        production_rank_of_ligand_best_candidate=(
            candidate_summary.production_rank_of_ligand_best
        ),
        rank_improvement=candidate_summary.rank_improvement,
        selected_pocket_equals_ligand_best=(
            candidate_summary.selected_pocket_equals_ligand_best
        ),
        leakage_audit_passed=leakage.passed,
        warnings=sorted(set(warnings)),
    )


def _write_outputs(
    *,
    validation_root: Path,
    ligand_pocket: LigandPocketValidation,
    ligand_grid: LigandGridValidation,
    known_site: KnownSiteValidation,
    candidate_rows: list[CandidateValidationRow],
    candidate_summary: CandidateComparisonSummary,
    leakage: LeakageAudit,
    summary: RetrospectiveValidationSummary,
) -> None:
    _write_json(
        validation_root / "retrospective_validation.json",
        {
            "ligand_vs_selected_pocket": ligand_pocket,
            "ligand_vs_final_grid": ligand_grid,
            "known_site_validation": known_site,
            "candidate_comparison": candidate_summary,
            "scientific_use": "retrospective_validation_only",
            "production_impact": "none",
        },
    )
    _write_candidate_csv(validation_root / "candidate_validation.csv", candidate_rows)
    _write_known_site_csv(validation_root / "known_site_validation.csv", known_site)
    _write_json(validation_root / "ligand_grid_validation.json", ligand_grid)
    _write_json(validation_root / "leakage_audit.json", leakage)
    _write_json(validation_root / "validation_summary.json", summary)


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        raise CaseStudyRetrospectiveValidationError("could not load case-study config") from error


def _load_ranking_summary(case_root: Path) -> RankingSummary:
    try:
        return RankingSummary.model_validate(
            json.loads((case_root / "ranking" / "ranking_summary.json").read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        raise CaseStudyRetrospectiveValidationError(
            "could not load ranking_summary.json"
        ) from error


def _load_ranking_table(case_root: Path) -> dict[str, RankingTableRow]:
    try:
        path = case_root / "ranking" / "ranking_table.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyRetrospectiveValidationError("could not load ranking_table.json") from error
    raw = payload.get("ranking_table") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyRetrospectiveValidationError("ranking_table.json must contain ranking_table")
    rows = [RankingTableRow.model_validate(item) for item in raw]
    return {row.pocket_id: row for row in rows}


def _load_candidates(case_root: Path) -> dict[str, PublicationFpocketCandidate]:
    try:
        path = case_root / "fpocket" / "fpocket_candidates.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyRetrospectiveValidationError(
            "could not load fpocket_candidates.json"
        ) from error
    raw = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyRetrospectiveValidationError(
            "fpocket_candidates.json must contain candidates"
        )
    candidates = [PublicationFpocketCandidate.model_validate(item) for item in raw]
    return {candidate.pocket_id: candidate for candidate in candidates}


def _load_metrics(case_root: Path) -> dict[str, EvidenceGeometryMetric]:
    try:
        path = case_root / "matching" / "evidence_geometry_metrics.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyRetrospectiveValidationError(
            "could not load evidence_geometry_metrics.json"
        ) from error
    raw = payload.get("metrics") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyRetrospectiveValidationError(
            "evidence_geometry_metrics.json must contain metrics"
        )
    metrics = [EvidenceGeometryMetric.model_validate(item) for item in raw]
    return {metric.pocket_id: metric for metric in metrics}


def _load_mappings(case_root: Path) -> list[PublicationResidueMapping]:
    path = case_root / "mapping" / "residue_mapping.json"
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyRetrospectiveValidationError(
            "could not load residue_mapping.json"
        ) from error
    raw = payload.get("mappings") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyRetrospectiveValidationError("residue_mapping.json must contain mappings")
    return [PublicationResidueMapping.model_validate(item) for item in raw]


def _load_grid_points(case_root: Path) -> list[tuple[float, float, float]]:
    try:
        payload = json.loads((case_root / "grid" / "grid_points.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyRetrospectiveValidationError("could not load grid_points.json") from error
    raw = payload.get("grid_points") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyRetrospectiveValidationError("grid_points.json must contain grid_points")
    points: list[tuple[float, float, float]] = []
    for item in raw:
        if isinstance(item, dict):
            x = _finite_float(item.get("x"))
            y = _finite_float(item.get("y"))
            z = _finite_float(item.get("z"))
            if x is not None and y is not None and z is not None:
                points.append((x, y, z))
    return points


def _load_candidate_alpha_spheres(
    case_root: Path,
    candidate: PublicationFpocketCandidate | None,
) -> list[tuple[str, float, float, float, float]]:
    if candidate is None or not candidate.alpha_sphere_file:
        return []
    try:
        path = case_root / candidate.alpha_sphere_file
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyRetrospectiveValidationError(
            "could not load candidate alpha spheres"
        ) from error
    raw = payload.get("alpha_spheres") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyRetrospectiveValidationError("alpha-sphere file must contain alpha_spheres")
    spheres: list[tuple[str, float, float, float, float]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        x = _finite_float(item.get("x"))
        y = _finite_float(item.get("y"))
        z = _finite_float(item.get("z"))
        radius = _finite_float(item.get("radius_angstrom"))
        if x is not None and y is not None and z is not None and radius is not None:
            spheres.append((str(item.get("sphere_id", "")), x, y, z, radius))
    return spheres


def _atom_alpha_coverage(
    atoms: list[LigandAtom],
    alpha_spheres: list[tuple[str, float, float, float, float]],
) -> NullableFloatMetric:
    if not atoms:
        return NullableFloatMetric(value=None, reason="known_ligand_atoms_not_found")
    if not alpha_spheres:
        return NullableFloatMetric(value=None, reason="alpha_spheres_unavailable")
    matched = sum(1 for atom in atoms if _atom_in_any_alpha_sphere(atom, alpha_spheres))
    return NullableFloatMetric(value=matched / len(atoms))


def _sphere_ligand_coverage(
    atoms: list[LigandAtom],
    alpha_spheres: list[tuple[str, float, float, float, float]],
) -> NullableFloatMetric:
    if not atoms:
        return NullableFloatMetric(value=None, reason="known_ligand_atoms_not_found")
    if not alpha_spheres:
        return NullableFloatMetric(value=None, reason="alpha_spheres_unavailable")
    matched = sum(
        1
        for _, x, y, z, radius in alpha_spheres
        if any(_distance((atom.x, atom.y, atom.z), (x, y, z)) <= radius for atom in atoms)
    )
    return NullableFloatMetric(value=matched / len(alpha_spheres))


def _box_coverage(
    atoms: list[LigandAtom],
    points: list[tuple[float, float, float]],
) -> NullableFloatMetric:
    if not atoms:
        return NullableFloatMetric(value=None, reason="known_ligand_atoms_not_found")
    if not points:
        return NullableFloatMetric(value=None, reason="selected_grid_points_unavailable")
    return NullableFloatMetric(value=_inside_box_count(atoms, points) / len(atoms))


def _grid_coverage(
    atoms: list[LigandAtom],
    points: list[tuple[float, float, float]],
    threshold: float | None,
) -> NullableFloatMetric:
    if not atoms:
        return NullableFloatMetric(value=None, reason="known_ligand_atoms_not_found")
    if not points or threshold is None:
        return NullableFloatMetric(value=None, reason="selected_grid_points_unavailable")
    matched = sum(
        1
        for atom in atoms
        if any(_distance((atom.x, atom.y, atom.z), point) <= threshold for point in points)
    )
    return NullableFloatMetric(value=matched / len(atoms))


def _nearest_alpha_surface_distances(
    atoms: list[LigandAtom],
    alpha_spheres: list[tuple[str, float, float, float, float]],
) -> list[float]:
    if not atoms or not alpha_spheres:
        return []
    values = []
    for atom in atoms:
        values.append(
            min(
                max(0.0, _distance((atom.x, atom.y, atom.z), (x, y, z)) - radius)
                for _, x, y, z, radius in alpha_spheres
            )
        )
    return values


def _nearest_point_distances(
    atoms: list[LigandAtom],
    points: list[tuple[float, float, float]],
) -> list[float]:
    if not atoms or not points:
        return []
    return [
        min(_distance((atom.x, atom.y, atom.z), point) for point in points)
        for atom in atoms
    ]


def _inside_box_count(
    atoms: list[LigandAtom],
    points: list[tuple[float, float, float]],
) -> int:
    if not atoms or not points:
        return 0
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    zs = [point[2] for point in points]
    return sum(
        1
        for atom in atoms
        if min(xs) <= atom.x <= max(xs)
        and min(ys) <= atom.y <= max(ys)
        and min(zs) <= atom.z <= max(zs)
    )


def _candidate_residue_keys(
    candidate: PublicationFpocketCandidate | None,
) -> set[StructureResidueKey]:
    if candidate is None:
        return set()
    return {
        StructureResidueKey(
            chain_id=residue.chain_id,
            residue_name=residue.residue_name,
            residue_number=residue.residue_number,
            insertion_code=residue.insertion_code,
        )
        for residue in candidate.pocket_residues
    }


def _mapped_residue_keys(mappings: list[PublicationResidueMapping]) -> set[StructureResidueKey]:
    keys = set()
    for mapping in mappings:
        if (
            mapping.mapping_status == "mapped"
            and mapping.mapped_pdb_residue_name is not None
            and mapping.mapped_pdb_residue_number is not None
        ):
            keys.add(
                StructureResidueKey(
                    chain_id=mapping.mapped_chain,
                    residue_name=mapping.mapped_pdb_residue_name,
                    residue_number=mapping.mapped_pdb_residue_number,
                    insertion_code=mapping.insertion_code,
                )
            )
    return keys


def _known_in_keys(
    known: KnownSiteResidueReference,
    keys: set[StructureResidueKey],
) -> bool:
    for key in keys:
        if key.residue_name.upper() != known.residue_name.upper():
            continue
        if key.residue_number != known.residue_number:
            continue
        if (key.insertion_code or "") != (known.insertion_code or ""):
            continue
        if known.chain_id is not None and key.chain_id != known.chain_id:
            continue
        return True
    return False


def _recall(numerator: int, denominator: int) -> NullableFloatMetric:
    if denominator == 0:
        return NullableFloatMetric(value=None, reason="known_site_residues_not_supplied")
    return NullableFloatMetric(value=numerator / denominator)


def _checksums(case_root: Path) -> dict[str, str]:
    checksums: dict[str, str] = {}
    missing = []
    for name, relative in UPSTREAM_PATTERNS.items():
        path = case_root / relative
        if not path.exists():
            missing.append(relative)
            continue
        checksums[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    if missing:
        raise CaseStudyRetrospectiveValidationError(
            "upstream artifacts required for leakage audit are missing: " + ", ".join(missing)
        )
    return checksums


def _leakage_audit(
    case_root: Path,
    before: dict[str, str],
    after: dict[str, str],
) -> LeakageAudit:
    records = [
        LeakageAuditRecord(
            artifact_name=name,
            path=UPSTREAM_PATTERNS[name],
            before_sha256=before[name],
            after_sha256=after[name],
            unchanged=before[name] == after[name],
        )
        for name in sorted(before)
    ]
    return LeakageAudit(
        passed=all(record.unchanged for record in records),
        artifacts=records,
    )


def _prepare_validation_outputs(validation_root: Path, overwrite: bool) -> None:
    paths = [
        validation_root / "retrospective_validation.json",
        validation_root / "candidate_validation.csv",
        validation_root / "known_site_validation.csv",
        validation_root / "ligand_grid_validation.json",
        validation_root / "leakage_audit.json",
        validation_root / "validation_summary.json",
    ]
    existing = [path for path in paths if path.exists()]
    if existing and not overwrite:
        raise CaseStudyRetrospectiveValidationError(
            "retrospective validation outputs already exist"
        )
    if overwrite:
        for path in existing:
            path.unlink()
    validation_root.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, payload: BaseModel | dict[str, Any]) -> None:
    if isinstance(payload, BaseModel):
        data = payload.model_dump(mode="json")
    else:
        data = {
            key: value.model_dump(mode="json")
            if isinstance(value, BaseModel)
            else [
                item.model_dump(mode="json") if isinstance(item, BaseModel) else item
                for item in value
            ]
            if isinstance(value, list)
            else value
            for key, value in payload.items()
        }
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if _looks_absolute(text):
        raise CaseStudyRetrospectiveValidationError("refusing to write absolute paths")
    _atomic_write_text(path, text)


def _write_candidate_csv(path: Path, rows: list[CandidateValidationRow]) -> None:
    fieldnames = [
        "pocket_id",
        "fpocket_native_rank",
        "production_rank",
        "evidence_jaccard",
        "evidence_f1",
        "retrospective_ligand_correspondence",
        "ligand_correspondence_reason",
        "selected_by_production",
    ]
    _write_csv(path, fieldnames, [row.model_dump(mode="json") for row in rows])


def _write_known_site_csv(path: Path, known_site: KnownSiteValidation) -> None:
    fieldnames = [
        "residue_name",
        "chain_id",
        "residue_number",
        "insertion_code",
        "provenance",
        "recovered_by_selected_pocket",
        "represented_in_literature_evidence",
        "represented_in_literature_pocket_intersection",
    ]
    rows = [
        {
            "residue_name": row.residue.residue_name,
            "chain_id": row.residue.chain_id or "",
            "residue_number": row.residue.residue_number,
            "insertion_code": row.residue.insertion_code or "",
            "provenance": row.residue.provenance,
            "recovered_by_selected_pocket": _bool(row.recovered_by_selected_pocket),
            "represented_in_literature_evidence": _bool(row.represented_in_literature_evidence),
            "represented_in_literature_pocket_intersection": _bool(
                row.represented_in_literature_pocket_intersection
            ),
        }
        for row in known_site.residues
    ]
    _write_csv(path, fieldnames, rows)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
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
            raise CaseStudyRetrospectiveValidationError("refusing to write absolute paths")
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


def _slice(line: str, start: int, stop: int) -> str:
    return line[start:stop] if len(line) >= start else ""


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _distance(first: tuple[float, float, float], second: tuple[float, float, float]) -> float:
    return math.sqrt(sum((left - right) ** 2 for left, right in zip(first, second, strict=True)))


def _atom_in_any_alpha_sphere(
    atom: LigandAtom,
    alpha_spheres: list[tuple[str, float, float, float, float]],
) -> bool:
    return any(
        _distance((atom.x, atom.y, atom.z), (x, y, z)) <= radius
        for _, x, y, z, radius in alpha_spheres
    )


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


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _ligand_identity(ligand: ValidationLigandReference) -> str:
    return (
        f"{ligand.residue_name}:{ligand.chain_id}:"
        f"{ligand.residue_number}{ligand.insertion_code or ''}"
    )


def _bool(value: bool) -> str:
    return "true" if value else "false"


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
