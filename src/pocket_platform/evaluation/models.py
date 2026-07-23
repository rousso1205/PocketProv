"""Pydantic models for benchmark-only matching policy evaluation."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class PolicyName(StrEnum):
    """Supported benchmark admission policies."""

    BASELINE_HARD_THRESHOLD = "baseline_hard_threshold"
    RECALL_DRIVEN = "recall_driven"
    MMEF = "mmef"


class CandidateState(StrEnum):
    """Benchmark-only candidate state assigned by a policy evaluator."""

    NO_CONTACT = "no_contact"
    CONTACT_BEARING = "contact_bearing"
    RANKABLE_GEOMETRIC = "rankable_geometric"
    STRICTLY_ACCEPTED = "strictly_accepted"
    REJECTED = "rejected"
    INDETERMINATE = "indeterminate"


class RawMatchEvidence(BaseModel):
    """Already-computed candidate evidence consumed by pure policy evaluators.

    This model intentionally contains no ligand coordinates, retrospective ligand
    validation results, file paths, service handles, or pipeline state.
    """

    candidate_id: str = Field(min_length=1)
    literature_pocket_id: str = Field(min_length=1)
    real_literature_pocket_id: str | None = None
    placeholder_literature_pocket_id: str | None = None
    matched_unique_residue_count: int = Field(ge=0)
    total_unique_literature_residue_count: int = Field(ge=0)
    candidate_residue_count: int = Field(ge=0)
    valid_contact_count: int = Field(ge=0)
    unique_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    precision: float | None = Field(default=None, ge=0.0, le=1.0)
    jaccard: float | None = Field(default=None, ge=0.0, le=1.0)
    minimum_contact_distance: float | None = Field(default=None, ge=0.0)
    median_contact_distance: float | None = Field(default=None, ge=0.0)
    maximum_contact_distance: float | None = Field(default=None, ge=0.0)
    mapping_provenance_complete: bool
    evidence_provenance_complete: bool
    unresolved_fatal_ambiguity: bool
    chain_ambiguity: bool
    existing_match_rejection_reasons: list[str] = Field(default_factory=list)


class PolicyThresholds(BaseModel):
    """Explicit thresholds supplied to a pure policy evaluator."""

    minimum_unique_recall: float = Field(ge=0.0, le=1.0)
    minimum_precision: float = Field(ge=0.0, le=1.0)
    minimum_jaccard: float = Field(ge=0.0, le=1.0)
    maximum_contact_distance: float = Field(ge=0.0)
    minimum_valid_contact_count: int = Field(ge=0)
    require_mapping_provenance: bool = True
    require_evidence_provenance: bool = True
    reject_fatal_ambiguity: bool = True


class DecisionTrace(BaseModel):
    """One deterministic criterion evaluation inside a policy decision."""

    criterion: str
    observed_value: Any
    required_condition: str
    passed: bool
    explanation: str


class PolicyDecision(BaseModel):
    """Benchmark policy decision for one candidate.

    `passed` means the candidate passed this policy evaluator's admission rule.
    It does not mean biological correctness, probability, or pipeline success.
    """

    policy_name: PolicyName
    candidate_id: str = Field(min_length=1)
    candidate_state: CandidateState
    eligible_for_ranking: bool
    strictly_accepted: bool
    passed: bool
    reasons: list[str] = Field(default_factory=list)
    failed_criteria: list[str] = Field(default_factory=list)
    evidence_snapshot: RawMatchEvidence
    decision_trace: list[DecisionTrace] = Field(default_factory=list)


class PolicyComparison(BaseModel):
    """Side-by-side comparison of benchmark policy decisions for one candidate."""

    candidate_id: str = Field(min_length=1)
    baseline_decision: PolicyDecision
    recall_decision: PolicyDecision
    mmef_decision: PolicyDecision
    policies_agree: bool
    disagreement_summary: list[str] = Field(default_factory=list)
