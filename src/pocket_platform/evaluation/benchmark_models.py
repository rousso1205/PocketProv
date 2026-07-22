"""Models for Stage 9c benchmark-only policy comparison runs."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator

from pocket_platform.evaluation.models import PolicyDecision, PolicyThresholds

NORMALIZED_EVIDENCE_SCHEMA_VERSION = "stage9c-normalized-evidence-v1"


class BenchmarkStatus(StrEnum):
    """Benchmark execution status."""

    TECHNICAL_SUCCESS = "technical_success"
    PARTIAL = "partial"
    FAILED = "failed"
    DRY_RUN = "dry_run"


class NormalizedEvidenceTarget(BaseModel):
    """Target metadata stored in normalized Stage 9c evidence JSON."""

    target_id: str = Field(min_length=1)
    target_name: str = Field(min_length=1)
    target_class: str = Field(min_length=1)


class NormalizedEvidenceDocument(BaseModel):
    """Normalized evidence document consumed by the Stage 9c adapter."""

    schema_version: str
    target: NormalizedEvidenceTarget
    candidates: list[dict[str, Any]] = Field(default_factory=list)


class BenchmarkTargetDefinition(BaseModel):
    """One target entry in a Stage 9c benchmark manifest."""

    target_id: str = Field(min_length=1)
    target_name: str = Field(min_length=1)
    target_class: str = Field(min_length=1)
    evidence_path: Path
    benchmark_split: str = "unspecified"
    notes: str | None = None

    @model_validator(mode="after")
    def paths_must_be_relative(self) -> BenchmarkTargetDefinition:
        """Require serialized evidence paths to remain repository-relative."""

        if self.evidence_path.is_absolute():
            msg = "evidence_path must be relative"
            raise ValueError(msg)
        if ".." in self.evidence_path.parts:
            msg = "evidence_path must not contain parent traversal"
            raise ValueError(msg)
        return self


class BenchmarkRunManifest(BaseModel):
    """Manifest defining a Stage 9c benchmark comparison run."""

    benchmark_id: str = Field(min_length=1)
    targets: list[BenchmarkTargetDefinition] = Field(min_length=1)
    baseline_thresholds: PolicyThresholds
    recall_thresholds: PolicyThresholds
    mmef_thresholds: PolicyThresholds
    output_root: Path = Path("benchmark_results")
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def output_root_must_be_relative(self) -> BenchmarkRunManifest:
        """Keep serialized output roots relative for portable manifests."""

        if self.output_root.is_absolute():
            msg = "output_root must be relative"
            raise ValueError(msg)
        if ".." in self.output_root.parts:
            msg = "output_root must not contain parent traversal"
            raise ValueError(msg)
        return self


class AdapterFailureRecord(BaseModel):
    """Evidence-adaptation failure preserved for benchmark audit."""

    target_id: str
    evidence_path: str
    reason: str


class CandidatePolicyComparisonRecord(BaseModel):
    """Per-candidate benchmark policy comparison record."""

    target_id: str
    target_class: str
    candidate_id: str
    literature_pocket_id: str
    raw_evidence: dict[str, Any]
    baseline_decision: PolicyDecision
    recall_decision: PolicyDecision
    mmef_decision: PolicyDecision
    policies_agree: bool
    disagreement_summary: list[str] = Field(default_factory=list)
    benchmark_labels: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class TargetPolicySummary(BaseModel):
    """Per-target Stage 9c policy-comparison summary."""

    target_id: str
    target_name: str
    target_class: str
    total_candidates: int
    contact_bearing_candidate_count: int
    baseline_eligible_count: int
    recall_eligible_count: int
    mmef_eligible_count: int
    baseline_strict_count: int
    recall_strict_count: int
    mmef_strict_count: int
    best_candidate_by_policy: dict[str, str | None]
    best_recall_by_policy: dict[str, float | None]
    best_precision_by_policy: dict[str, float | None]
    best_jaccard_by_policy: dict[str, float | None]
    policy_agreement_count: int
    policy_disagreement_count: int
    indeterminate_count: int
    failed_adapter_count: int
    warnings: list[str] = Field(default_factory=list)


class ClassPolicySummary(BaseModel):
    """Per-target-class aggregate benchmark summary."""

    target_class: str
    target_count: int
    candidate_count: int
    baseline_eligible_count: int
    recall_eligible_count: int
    mmef_eligible_count: int
    baseline_strict_count: int
    recall_strict_count: int
    mmef_strict_count: int


class BenchmarkPolicySummary(BaseModel):
    """Aggregate Stage 9c benchmark comparison summary."""

    benchmark_id: str
    target_count: int
    candidate_count: int
    baseline_eligible_count: int
    recall_eligible_count: int
    mmef_eligible_count: int
    baseline_strict_count: int
    recall_strict_count: int
    mmef_strict_count: int
    policy_agreement_rate: float
    policy_disagreement_rate: float
    indeterminate_rate: float
    per_target_summaries: list[TargetPolicySummary]
    per_class_summaries: list[ClassPolicySummary]
    warnings: list[str] = Field(default_factory=list)
    benchmark_status: BenchmarkStatus
    technical_success: bool
    scientific_interpretation_ready: bool
    ordering_label: str = "benchmark_policy_ordering"


class BenchmarkRunAudit(BaseModel):
    """Deterministic audit metadata for one Stage 9c run."""

    benchmark_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    dry_run: bool
    strict_adapter_mode: bool
    target_count_planned: int
    target_count_completed: int
    candidate_count: int
    output_files: list[str] = Field(default_factory=list)


class BenchmarkRunResult(BaseModel):
    """In-memory result returned by the Stage 9c benchmark runner."""

    benchmark_id: str
    output_directory: Path | None
    dry_run: bool
    technical_success: bool
    scientific_interpretation_ready: bool
    candidate_records: list[CandidatePolicyComparisonRecord] = Field(default_factory=list)
    target_summaries: list[TargetPolicySummary] = Field(default_factory=list)
    benchmark_summary: BenchmarkPolicySummary | None = None
    adapter_failures: list[AdapterFailureRecord] = Field(default_factory=list)
    planned_targets: list[BenchmarkTargetDefinition] = Field(default_factory=list)
