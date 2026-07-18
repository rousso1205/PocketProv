"""Schemas for matching literature-supported pockets to Fpocket geometry."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from pocket_platform.schemas.common import Confidence, ResidueIdentity, WarningRecord
from pocket_platform.schemas.fpocket import FpocketCandidate
from pocket_platform.schemas.mapping import InterfacePocketMapping


class ResiduePocketContact(BaseModel):
    """Contact between a mapped literature residue and a geometric pocket."""

    residue: ResidueIdentity
    candidate_id: str
    contact_fraction: Confidence
    minimum_distance_angstrom: float | None = Field(default=None, ge=0.0)


class PocketMatchMetrics(BaseModel):
    """Deterministic matching metrics, not biological probabilities."""

    literature_recall: Confidence | None = None
    candidate_precision: Confidence | None = None
    jaccard_similarity: Confidence | None = None
    mean_residue_to_pocket_distance_angstrom: float | None = Field(default=None, ge=0.0)
    ranking_score: float | None = None
    ranking_score_label: Literal["score_not_probability"] = "score_not_probability"
    literature_residue_denominator: int = Field(ge=0)
    matched_literature_residue_count: int = Field(ge=0)
    denominator_basis: Literal[
        "retained_target_residues",
        "successfully_mapped_residues",
        "spatially_resolved_residues",
    ]
    denominator_source_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def recall_must_match_explicit_denominator(self) -> PocketMatchMetrics:
        """Validate recall against explicit denominator provenance."""

        if self.matched_literature_residue_count > self.literature_residue_denominator:
            msg = "matched_literature_residue_count cannot exceed literature_residue_denominator"
            raise ValueError(msg)
        expected_recall = (
            0.0
            if self.literature_residue_denominator == 0
            else self.matched_literature_residue_count / self.literature_residue_denominator
        )
        if self.literature_recall is None:
            msg = "literature_recall is required when denominator provenance is supplied"
            raise ValueError(msg)
        if abs(self.literature_recall - expected_recall) > 1e-9:
            msg = "literature_recall must equal matched_literature_residue_count / denominator"
            raise ValueError(msg)
        return self


class PocketMatchResult(BaseModel):
    """Match between a mapped literature pocket and an Fpocket candidate."""

    match_id: str
    interface_mapping: InterfacePocketMapping
    fpocket_candidate: FpocketCandidate
    contacts: list[ResiduePocketContact] = Field(default_factory=list)
    metrics: PocketMatchMetrics
    warnings: list[WarningRecord] = Field(default_factory=list)


class MergeDecision(BaseModel):
    """Decision to merge or not merge Fpocket candidates."""

    decision_id: str
    candidate_ids: list[str] = Field(min_length=2)
    should_merge: bool
    reason: str
    spatially_adjacent: bool
    same_literature_pocket: bool
    ligand_validation_only: bool = False


class MergedPocket(BaseModel):
    """Merged geometric pocket preserving original Fpocket components."""

    merged_id: str
    component_candidates: list[FpocketCandidate] = Field(min_length=1)
    merge_decision: MergeDecision
    metrics: PocketMatchMetrics
    information_type: str = "merged_predicted_geometry"

    @model_validator(mode="after")
    def component_ids_must_match_merge_decision(self) -> MergedPocket:
        """Ensure merged-pocket components are exactly the decided candidates."""

        decision_ids = self.merge_decision.candidate_ids
        component_ids = [candidate.candidate_id for candidate in self.component_candidates]
        if len(decision_ids) != len(set(decision_ids)):
            msg = "merge_decision.candidate_ids must not contain duplicates"
            raise ValueError(msg)
        if len(component_ids) != len(set(component_ids)):
            msg = "component_candidates must not contain duplicate candidate IDs"
            raise ValueError(msg)
        if set(decision_ids) != set(component_ids):
            msg = "merge_decision.candidate_ids must match component candidate IDs exactly"
            raise ValueError(msg)
        return self
