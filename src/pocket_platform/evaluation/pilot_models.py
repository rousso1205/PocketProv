"""Models for Stage 9d pilot multi-protein benchmark runs."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator


class PilotFailureCategory(StrEnum):
    """Stable Stage 9d failure categories."""

    MISSING_INPUT = "missing_input"
    STAGE8_TECHNICAL_FAILURE = "stage8_technical_failure"
    STAGE8_SCIENTIFIC_NON_PASS = "stage8_scientific_non_pass"
    EVIDENCE_EXPORT_FAILURE = "evidence_export_failure"
    UNSUPPORTED_STAGE8_ARTIFACT = "unsupported_stage8_artifact"
    POLICY_BENCHMARK_FAILURE = "policy_benchmark_failure"
    RETROSPECTIVE_VALIDATION_UNAVAILABLE = "retrospective_validation_unavailable"
    INVALID_MANIFEST = "invalid_manifest"
    EXECUTION_MODE_UNSUPPORTED = "execution_mode_unsupported"
    ANOTHER_EXPLICIT_CATEGORY = "another_explicit_category"


class PilotTargetDefinition(BaseModel):
    """One target in a benchmark-only Stage 9d pilot manifest."""

    target_id: str = Field(min_length=1)
    target_name: str = Field(min_length=1)
    gene_symbol: str | None = None
    target_class: str = Field(min_length=1)
    structure_path: Path
    article_path: Path
    preferred_ligand_resname: str | None = None
    expected_site_type: str | None = None
    benchmark_split: str = "pilot"
    stage8_output_path: Path | None = None
    normalized_evidence_path: Path | None = None
    retrospective_validation_path: Path | None = None
    enabled: bool = True
    notes: str | None = None

    @model_validator(mode="after")
    def paths_must_be_relative(self) -> PilotTargetDefinition:
        """Keep serialized target paths portable and non-injective."""

        for field_name in (
            "structure_path",
            "article_path",
            "stage8_output_path",
            "normalized_evidence_path",
            "retrospective_validation_path",
        ):
            value = getattr(self, field_name)
            if value is None:
                continue
            _validate_relative_path(field_name, value)
        return self


class PilotBenchmarkManifest(BaseModel):
    """Manifest for a Stage 9d pilot multi-protein benchmark."""

    benchmark_id: str = Field(min_length=1)
    targets: list[PilotTargetDefinition] = Field(min_length=1)
    stage9c_manifest_path: Path | None = None
    output_root: Path = Path("benchmark_results")
    strict_target_mode: bool = False
    continue_on_target_failure: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def paths_must_be_relative(self) -> PilotBenchmarkManifest:
        """Keep serialized pilot paths relative for reproducible runs."""

        _validate_relative_path("output_root", self.output_root)
        if self.stage9c_manifest_path is not None:
            _validate_relative_path("stage9c_manifest_path", self.stage9c_manifest_path)
        return self


class EvidenceExportResult(BaseModel):
    """Result of adapting one frozen Stage 8 target to Stage 9c evidence."""

    target_id: str
    status: str
    normalized_evidence_path: str | None = None
    normalized_candidate_count: int = 0
    fpocket_candidate_count: int | None = None
    stage8_status: str
    warnings: list[str] = Field(default_factory=list)


class PilotTargetResult(BaseModel):
    """Per-target Stage 9d pilot result.

    Known-pocket and ligand fields are validation-only and must never be passed
    back into production matching, ranking, or grid generation.
    """

    target_id: str
    target_class: str
    technical_success: bool
    stage8_status: str
    evidence_export_status: str
    stage9c_status: str
    retrospective_validation_status: str
    fpocket_candidate_count: int = 0
    normalized_candidate_count: int = 0
    baseline_eligible_count: int = 0
    recall_eligible_count: int = 0
    mmef_eligible_count: int = 0
    baseline_strict_count: int = 0
    recall_strict_count: int = 0
    mmef_strict_count: int = 0
    policy_agreement_rate: float | None = None
    policy_disagreement_rate: float | None = None
    known_pocket_top1_by_policy: dict[str, bool | None] = Field(default_factory=dict)
    known_pocket_top3_by_policy: dict[str, bool | None] = Field(default_factory=dict)
    ligand_box_coverage: float | None = None
    ligand_grid_coverage: float | None = None
    alpha_sphere_coverage: float | None = None
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class PilotClassSummary(BaseModel):
    """Per-protein-class aggregate Stage 9d pilot summary."""

    target_class: str
    target_count: int
    candidate_count: int
    baseline_eligible_count: int
    recall_eligible_count: int
    mmef_eligible_count: int
    baseline_strict_count: int
    recall_strict_count: int
    mmef_strict_count: int


class PilotBenchmarkSummary(BaseModel):
    """Aggregate Stage 9d pilot benchmark summary."""

    benchmark_id: str
    target_count: int
    completed_target_count: int
    failed_target_count: int
    protein_class_count: int
    candidate_count: int
    baseline_eligible_count: int
    recall_eligible_count: int
    mmef_eligible_count: int
    baseline_strict_count: int
    recall_strict_count: int
    mmef_strict_count: int
    policy_agreement_rate: float | None = None
    policy_disagreement_rate: float | None = None
    top1_recovery_by_policy: dict[str, float | None] = Field(default_factory=dict)
    top3_recovery_by_policy: dict[str, float | None] = Field(default_factory=dict)
    ligand_coverage_summaries: dict[str, float | None] = Field(default_factory=dict)
    per_target_results: list[PilotTargetResult] = Field(default_factory=list)
    per_class_summaries: list[PilotClassSummary] = Field(default_factory=list)
    failure_categories: list[str] = Field(default_factory=list)
    technical_success: bool
    scientific_interpretation_ready: bool
    warnings: list[str] = Field(default_factory=list)


class PilotRunAudit(BaseModel):
    """Runtime audit for a Stage 9d pilot run."""

    benchmark_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    dry_run: bool
    frozen_output_only: bool
    target_count_planned: int
    target_count_completed: int
    output_files: list[str] = Field(default_factory=list)


class PilotRunResult(BaseModel):
    """In-memory result returned by the Stage 9d pilot runner."""

    benchmark_id: str
    output_directory: Path | None
    dry_run: bool
    technical_success: bool
    scientific_interpretation_ready: bool
    target_results: list[PilotTargetResult] = Field(default_factory=list)
    summary: PilotBenchmarkSummary | None = None
    planned_targets: list[PilotTargetDefinition] = Field(default_factory=list)


def _validate_relative_path(field_name: str, path: Path) -> None:
    if path.is_absolute():
        msg = f"{field_name} must be relative"
        raise ValueError(msg)
    if ".." in path.parts:
        msg = f"{field_name} must not contain parent traversal"
        raise ValueError(msg)
