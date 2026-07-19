"""Explainable baseline scoring for literature-guided pocket candidates."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from pocket_platform.config import RankingSettings
from pocket_platform.matching.pocket_matcher import CandidatePocketMatchAudit
from pocket_platform.merging.merge_engine import MergedPocketAudit
from pocket_platform.ranking.descriptor_normalization import DescriptorNormalizationResult
from pocket_platform.ranking.explanation import build_ranking_explanation
from pocket_platform.schemas.common import WarningRecord

ScoreLabel = Literal["score_not_probability"]
PocketKind = Literal["unmerged", "merged"]


class RankingComponent(BaseModel):
    """One bounded evidence component used or excluded by baseline ranking."""

    name: str
    raw_value: float | None = None
    applied_weight: float = Field(ge=0.0)
    normalized_contribution: float = Field(default=0.0, ge=0.0)
    is_available: bool
    exclusion_reason: str | None = None

    @model_validator(mode="after")
    def validate_component_value(self) -> RankingComponent:
        """Reject invalid component values rather than inventing defaults."""

        if self.raw_value is not None:
            if math.isnan(self.raw_value) or math.isinf(self.raw_value):
                msg = f"{self.name} must be finite"
                raise ValueError(msg)
            if self.raw_value < 0.0 or self.raw_value > 1.0:
                msg = f"{self.name} must be between 0 and 1"
                raise ValueError(msg)
        if self.is_available and self.raw_value is None:
            msg = f"{self.name} cannot be available without a raw_value"
            raise ValueError(msg)
        if not self.is_available and not self.exclusion_reason:
            msg = f"{self.name} requires an exclusion_reason when unavailable"
            raise ValueError(msg)
        return self


class ScoringInput(BaseModel):
    """Canonical bounded inputs for one pocket ranking calculation."""

    pocket_id: str
    pocket_kind: PocketKind
    literature_recall: float | None = None
    candidate_precision: float | None = None
    jaccard_similarity: float | None = None
    mapping_quality: float | None = None
    evidence_completeness: float | None = None
    fpocket_score: float | None = Field(
        default=None,
        description="Per-job normalized Fpocket score for ranking, not raw parser output.",
    )
    druggability_score: float | None = Field(
        default=None,
        description="Per-job normalized druggability score for ranking, not raw parser output.",
    )
    mapping_ambiguity_remains: bool = False
    fpocket_descriptors_incomplete: bool = False
    provenance: str = Field(default="baseline_ranking")

    @model_validator(mode="after")
    def values_must_be_valid_scores(self) -> ScoringInput:
        """Validate all supplied component scores as finite values in [0, 1]."""

        for name, value in self.component_values().items():
            if value is None:
                continue
            if math.isnan(value) or math.isinf(value):
                msg = f"{name} must be finite"
                raise ValueError(msg)
            if value < 0.0 or value > 1.0:
                msg = f"{name} must be between 0 and 1"
                raise ValueError(msg)
        return self

    def component_values(self) -> dict[str, float | None]:
        """Return score components keyed by ranking configuration term."""

        return {
            "literature_recall": self.literature_recall,
            "candidate_precision": self.candidate_precision,
            "jaccard_similarity": self.jaccard_similarity,
            "mapping_quality": self.mapping_quality,
            "evidence_completeness": self.evidence_completeness,
            "fpocket_score": self.fpocket_score,
            "druggability_score": self.druggability_score,
        }


class RankedPocket(BaseModel):
    """Ranked candidate with score breakdown and deterministic explanation."""

    rank: int = Field(ge=1)
    pocket_id: str
    pocket_kind: PocketKind
    ranking_score: float = Field(ge=0.0, le=1.0)
    score_label: ScoreLabel = "score_not_probability"
    components: list[RankingComponent]
    explanation: str
    warnings: list[WarningRecord] = Field(default_factory=list)
    provenance: str


class PocketRankingResult(BaseModel):
    """Ordered ranking output before grid generation or validation."""

    ranked_pockets: list[RankedPocket] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)


class RankingScorer:
    """Compute deterministic explainable baseline ranking scores."""

    def __init__(self, settings: RankingSettings) -> None:
        self.settings = settings

    def score_inputs(self, inputs: list[ScoringInput]) -> PocketRankingResult:
        """Score and deterministically order candidate or merged pockets."""

        scored = [self._score_one(item) for item in inputs]
        ordered = sorted(
            scored,
            key=lambda item: (
                -item.ranking_score,
                _kind_sort_key(item.pocket_kind),
                item.pocket_id,
            ),
        )
        ranked = [
            item.model_copy(update={"rank": index + 1})
            for index, item in enumerate(ordered)
        ]
        return PocketRankingResult(ranked_pockets=ranked)

    def score_unmerged(
        self,
        audit: CandidatePocketMatchAudit,
        descriptor_normalization: DescriptorNormalizationResult | None = None,
    ) -> RankedPocket:
        """Build a ranking record from one unmerged matching audit."""

        candidate = audit.match_result.fpocket_candidate
        metrics = audit.match_result.metrics
        descriptor_values = _normalized_descriptor_values(
            descriptor_normalization,
            [candidate.candidate_id],
        )
        return self._score_one(
            ScoringInput(
                pocket_id=candidate.candidate_id,
                pocket_kind="unmerged",
                literature_recall=metrics.literature_recall,
                candidate_precision=metrics.candidate_precision,
                jaccard_similarity=metrics.jaccard_similarity,
                mapping_quality=audit.mapping_quality,
                evidence_completeness=audit.evidence_completeness,
                fpocket_score=descriptor_values["score"],
                druggability_score=descriptor_values["druggability_score"],
                mapping_ambiguity_remains=_audit_has_ambiguity(audit),
                fpocket_descriptors_incomplete=_descriptors_incomplete(
                    descriptor_normalization,
                    [candidate.candidate_id],
                ),
                provenance=audit.match_result.match_id,
            )
        )

    def score_merged(
        self,
        audit: MergedPocketAudit,
        descriptor_normalization: DescriptorNormalizationResult | None = None,
    ) -> RankedPocket:
        """Build a ranking record from one merged-pocket audit."""

        candidate_ids = [
            candidate.candidate_id for candidate in audit.merged_pocket.component_candidates
        ]
        descriptor_values = _normalized_descriptor_values(
            descriptor_normalization,
            candidate_ids,
        )
        return self._score_one(
            ScoringInput(
                pocket_id=audit.merged_pocket.merged_id,
                pocket_kind="merged",
                literature_recall=audit.merged_pocket.metrics.literature_recall,
                candidate_precision=audit.merged_pocket.metrics.candidate_precision,
                jaccard_similarity=audit.merged_pocket.metrics.jaccard_similarity,
                mapping_quality=_mean_or_none(_component_mapping_quality(audit)),
                evidence_completeness=_mean_or_none(_component_evidence_completeness(audit)),
                fpocket_score=descriptor_values["score"],
                druggability_score=descriptor_values["druggability_score"],
                mapping_ambiguity_remains=_merged_audit_has_ambiguity(audit),
                fpocket_descriptors_incomplete=_descriptors_incomplete(
                    descriptor_normalization,
                    candidate_ids,
                ),
                provenance=audit.merged_pocket.merged_id,
            )
        )

    def _score_one(self, scoring_input: ScoringInput) -> RankedPocket:
        weights = self.settings.weights()
        available_weight = sum(
            weight
            for name, weight in weights.items()
            if scoring_input.component_values()[name] is not None and weight > 0.0
        )
        components: list[RankingComponent] = []
        for name, weight in weights.items():
            raw_value = scoring_input.component_values()[name]
            if raw_value is None:
                components.append(
                    RankingComponent(
                        name=name,
                        raw_value=None,
                        applied_weight=weight,
                        normalized_contribution=0.0,
                        is_available=False,
                        exclusion_reason="missing",
                    )
                )
                continue
            contribution = (
                0.0 if available_weight == 0.0 else (raw_value * weight) / available_weight
            )
            components.append(
                RankingComponent(
                    name=name,
                    raw_value=raw_value,
                    applied_weight=weight,
                    normalized_contribution=contribution,
                    is_available=True,
                )
            )

        score = sum(component.normalized_contribution for component in components)
        if not any(component.is_available for component in components) or score == 0.0:
            score = 0.0
        warnings = _ranking_warnings(scoring_input, components)
        explanation = build_ranking_explanation(
            pocket_id=scoring_input.pocket_id,
            pocket_kind=scoring_input.pocket_kind,
            ranking_score=score,
            components=components,
            mapping_ambiguity_remains=scoring_input.mapping_ambiguity_remains,
            fpocket_descriptors_incomplete=scoring_input.fpocket_descriptors_incomplete,
        )
        return RankedPocket(
            rank=1,
            pocket_id=scoring_input.pocket_id,
            pocket_kind=scoring_input.pocket_kind,
            ranking_score=score,
            components=components,
            explanation=explanation,
            warnings=warnings,
            provenance=scoring_input.provenance,
        )


def _kind_sort_key(kind: PocketKind) -> int:
    return 0 if kind == "merged" else 1


def _ranking_warnings(
    scoring_input: ScoringInput,
    components: list[RankingComponent],
) -> list[WarningRecord]:
    warnings: list[WarningRecord] = []
    unavailable = [component.name for component in components if not component.is_available]
    if unavailable:
        warnings.append(
            WarningRecord(
                code="ranking_components_unavailable",
                message="ranking score excluded unavailable components: " + ", ".join(unavailable),
                related_id=scoring_input.pocket_id,
            )
        )
    if scoring_input.mapping_ambiguity_remains:
        warnings.append(
            WarningRecord(
                code="mapping_ambiguity_remains",
                message="mapping ambiguity remains in ranking audit",
                related_id=scoring_input.pocket_id,
            )
        )
    if scoring_input.fpocket_descriptors_incomplete:
        warnings.append(
            WarningRecord(
                code="fpocket_descriptors_incomplete",
                message="one or more Fpocket descriptors are missing",
                related_id=scoring_input.pocket_id,
            )
        )
    return warnings


def _audit_has_ambiguity(audit: CandidatePocketMatchAudit) -> bool:
    return len({residue_audit.source_mention_id for residue_audit in audit.residue_audits}) < len(
        audit.residue_audits
    )


def _merged_audit_has_ambiguity(audit: MergedPocketAudit) -> bool:
    contact_count = sum(len(match.contacts) for match in audit.component_match_results)
    source_count = len(
        {
            contact.residue.model_dump_json()
            for match in audit.component_match_results
            for contact in match.contacts
        }
    )
    return contact_count != source_count


def _component_mapping_quality(audit: MergedPocketAudit) -> list[float]:
    values: list[float] = []
    for match in audit.component_match_results:
        confidences = [contact.contact_fraction for contact in match.contacts]
        if confidences:
            values.append(sum(confidences) / len(confidences))
    return values


def _component_evidence_completeness(audit: MergedPocketAudit) -> list[float]:
    return [
        1.0
        for match in audit.component_match_results
        if match.metrics.matched_literature_residue_count > 0
    ]


def _mean_or_none(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _normalized_descriptor_values(
    normalization: DescriptorNormalizationResult | None,
    candidate_ids: list[str],
) -> dict[str, float | None]:
    if normalization is None:
        return {"score": None, "druggability_score": None}
    return {
        "score": _mean_or_none(
            [
                value
                for candidate_id in candidate_ids
                if (value := normalization.normalized_value(candidate_id, "score")) is not None
            ]
        ),
        "druggability_score": _mean_or_none(
            [
                value
                for candidate_id in candidate_ids
                if (
                    value := normalization.normalized_value(
                        candidate_id,
                        "druggability_score",
                    )
                )
                is not None
            ]
        ),
    }


def _descriptors_incomplete(
    normalization: DescriptorNormalizationResult | None,
    candidate_ids: list[str],
) -> bool:
    if normalization is None:
        return True
    return any(
        normalization.candidate_has_missing_descriptors(candidate_id)
        for candidate_id in candidate_ids
    )
