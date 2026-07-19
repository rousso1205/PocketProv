import pytest
from pydantic import ValidationError

from pocket_platform.config import RankingSettings
from pocket_platform.ranking.explanation import build_ranking_explanation
from pocket_platform.ranking.scorer import (
    RankedPocket,
    RankingComponent,
    RankingScorer,
    ScoringInput,
)


def test_deterministic_explanation_contains_required_evidence_states() -> None:
    components = [
        RankingComponent(
            name="literature_recall",
            raw_value=1.0,
            applied_weight=0.3,
            normalized_contribution=0.75,
            is_available=True,
        ),
        RankingComponent(
            name="fpocket_score",
            raw_value=None,
            applied_weight=0.05,
            is_available=False,
            exclusion_reason="missing",
        ),
    ]

    explanation = build_ranking_explanation(
        pocket_id="pocket1",
        pocket_kind="unmerged",
        ranking_score=0.75,
        components=components,
        mapping_ambiguity_remains=True,
        fpocket_descriptors_incomplete=True,
    )

    assert explanation == build_ranking_explanation(
        pocket_id="pocket1",
        pocket_kind="unmerged",
        ranking_score=0.75,
        components=components,
        mapping_ambiguity_remains=True,
        fpocket_descriptors_incomplete=True,
    )
    assert "strongest evidence is literature_recall" in explanation
    assert "missing evidence: fpocket_score" in explanation
    assert "mapping ambiguity remains" in explanation
    assert "Fpocket descriptors are incomplete" in explanation
    assert "score_not_probability" in explanation
    assert "probability" not in explanation.replace("score_not_probability", "")
    assert "confidence" not in explanation.casefold()
    assert "likelihood" not in explanation.casefold()


def test_explanation_describes_merged_or_unmerged_status() -> None:
    merged = RankingScorer(RankingSettings()).score_inputs(
        [ScoringInput(pocket_id="merged_a_b", pocket_kind="merged", literature_recall=1.0)]
    ).ranked_pockets[0]
    unmerged = RankingScorer(RankingSettings()).score_inputs(
        [ScoringInput(pocket_id="pocket1", pocket_kind="unmerged", literature_recall=1.0)]
    ).ranked_pockets[0]

    assert "is a merged pocket" in merged.explanation
    assert "is a unmerged pocket" in unmerged.explanation


def test_component_rejects_invalid_nan() -> None:
    with pytest.raises(ValidationError, match="finite"):
        RankingComponent(
            name="literature_recall",
            raw_value=float("nan"),
            applied_weight=0.3,
            is_available=True,
        )


def test_ranked_pocket_score_label_is_strict() -> None:
    with pytest.raises(ValidationError):
        RankedPocket(
            rank=1,
            pocket_id="pocket1",
            pocket_kind="unmerged",
            ranking_score=1.0,
            score_label="probability",
            components=[],
            explanation="score only",
            provenance="test",
        )
