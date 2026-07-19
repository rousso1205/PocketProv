import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from pocket_platform.config import RankingSettings
from pocket_platform.matching.pocket_matcher import CandidatePocketMatchAudit
from pocket_platform.ranking.scorer import (
    RankedPocket,
    RankingComponent,
    RankingScorer,
    ScoringInput,
)
from pocket_platform.schemas.common import (
    AtomCoordinate,
    EvidenceSpan,
    FileArtifact,
    ResidueIdentity,
)
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet
from pocket_platform.schemas.literature import ExtractedLiteraturePocket, ExtractedResidueMention
from pocket_platform.schemas.mapping import InterfacePocketMapping
from pocket_platform.schemas.matching import PocketMatchMetrics, PocketMatchResult


def test_complete_evidence_scores_weighted_sum() -> None:
    result = scorer().score_inputs(
        [
            ScoringInput(
                pocket_id="pocket1",
                pocket_kind="unmerged",
                literature_recall=1.0,
                candidate_precision=0.5,
                jaccard_similarity=0.5,
                mapping_quality=1.0,
                evidence_completeness=1.0,
                fpocket_score=0.2,
                druggability_score=0.8,
            )
        ]
    )

    ranked = result.ranked_pockets[0]
    assert ranked.ranking_score == pytest.approx(0.75)
    assert ranked.score_label == "score_not_probability"
    assert sum(component.normalized_contribution for component in ranked.components) == (
        pytest.approx(ranked.ranking_score)
    )


def test_partial_missing_evidence_renormalizes_available_weights() -> None:
    ranked = scorer().score_inputs(
        [
            ScoringInput(
                pocket_id="pocket1",
                pocket_kind="unmerged",
                literature_recall=1.0,
                candidate_precision=0.5,
                jaccard_similarity=None,
                mapping_quality=None,
                evidence_completeness=1.0,
                fpocket_score=None,
                druggability_score=None,
            )
        ]
    ).ranked_pockets[0]

    assert ranked.ranking_score == pytest.approx((0.3 * 1.0 + 0.2 * 0.5 + 0.1 * 1.0) / 0.6)
    unavailable = {component.name for component in ranked.components if not component.is_available}
    assert unavailable == {
        "jaccard_similarity",
        "mapping_quality",
        "fpocket_score",
        "druggability_score",
    }
    assert ranked.warnings[0].code == "ranking_components_unavailable"


def test_all_evidence_missing_scores_zero_without_positive_defaults() -> None:
    ranked = scorer().score_inputs(
        [ScoringInput(pocket_id="pocket1", pocket_kind="unmerged")]
    ).ranked_pockets[0]

    assert ranked.ranking_score == 0.0
    assert all(component.normalized_contribution == 0.0 for component in ranked.components)


def test_all_evidence_zero_scores_zero() -> None:
    ranked = scorer().score_inputs(
        [
            ScoringInput(
                pocket_id="pocket1",
                pocket_kind="unmerged",
                literature_recall=0.0,
                candidate_precision=0.0,
                jaccard_similarity=0.0,
                mapping_quality=0.0,
                evidence_completeness=0.0,
                fpocket_score=0.0,
                druggability_score=0.0,
            )
        ]
    ).ranked_pockets[0]

    assert ranked.ranking_score == 0.0


def test_parsed_zero_fpocket_score_is_available_not_missing() -> None:
    ranked = scorer().score_inputs(
        [
            ScoringInput(
                pocket_id="pocket1",
                pocket_kind="unmerged",
                fpocket_score=0.0,
                druggability_score=1.0,
            )
        ]
    ).ranked_pockets[0]

    fpocket_component = component(ranked, "fpocket_score")
    assert fpocket_component.is_available is True
    assert fpocket_component.raw_value == 0.0
    assert fpocket_component.exclusion_reason is None


def test_missing_fpocket_score_is_excluded() -> None:
    ranked = scorer().score_inputs(
        [
            ScoringInput(
                pocket_id="pocket1",
                pocket_kind="unmerged",
                fpocket_score=None,
                druggability_score=0.7,
            )
        ]
    ).ranked_pockets[0]

    fpocket_component = component(ranked, "fpocket_score")
    assert fpocket_component.is_available is False
    assert fpocket_component.exclusion_reason == "missing"


def test_merged_and_unmerged_candidates_can_be_compared() -> None:
    unmerged = candidate("pocket1", score=0.2, druggability=0.2)
    merged_component_a = candidate("pocket2", score=0.8, druggability=0.8)
    merged_component_b = candidate("pocket3", score=0.8, druggability=0.8)
    scorer_model = scorer()

    ranked = scorer_model.score_inputs(
        [
            ScoringInput(
                pocket_id="pocket1",
                pocket_kind="unmerged",
                literature_recall=0.5,
                candidate_precision=0.5,
                jaccard_similarity=0.5,
                mapping_quality=0.5,
                evidence_completeness=0.5,
                fpocket_score=0.2,
                druggability_score=0.2,
            ),
            ScoringInput(
                pocket_id="merged_pocket2_pocket3",
                pocket_kind="merged",
                literature_recall=1.0,
                candidate_precision=1.0,
                jaccard_similarity=1.0,
                mapping_quality=1.0,
                evidence_completeness=1.0,
                fpocket_score=0.8,
                druggability_score=0.8,
            ),
        ]
    ).ranked_pockets

    assert [item.pocket_id for item in ranked] == ["merged_pocket2_pocket3", "pocket1"]
    assert merged_component_a.descriptors.score == merged_component_b.descriptors.score
    assert scorer_model.score_unmerged(
        match_audit(unmerged, recall=0.5, precision=0.5, jaccard=0.5)
    ).pocket_id == "pocket1"


def test_stable_tie_breaking_prefers_merged_then_id() -> None:
    ranked = scorer().score_inputs(
        [
            ScoringInput(pocket_id="pocket_b", pocket_kind="unmerged", literature_recall=1.0),
            ScoringInput(pocket_id="pocket_a", pocket_kind="unmerged", literature_recall=1.0),
            ScoringInput(pocket_id="merged_z", pocket_kind="merged", literature_recall=1.0),
        ]
    ).ranked_pockets

    assert [item.pocket_id for item in ranked] == ["merged_z", "pocket_a", "pocket_b"]
    assert [item.rank for item in ranked] == [1, 2, 3]


def test_invalid_nan_input_is_rejected() -> None:
    with pytest.raises(ValidationError, match="must be finite"):
        ScoringInput(
            pocket_id="pocket1",
            pocket_kind="unmerged",
            literature_recall=math.nan,
        )


def test_invalid_negative_component_is_rejected() -> None:
    with pytest.raises(ValidationError, match="between 0 and 1"):
        ScoringInput(
            pocket_id="pocket1",
            pocket_kind="unmerged",
            literature_recall=-0.1,
        )


def test_score_label_cannot_be_probability_confidence_or_likelihood() -> None:
    ranked = scorer().score_inputs(
        [ScoringInput(pocket_id="pocket1", pocket_kind="unmerged", literature_recall=1.0)]
    ).ranked_pockets[0]

    for invalid_label in ["probability", "confidence", "likelihood"]:
        with pytest.raises(ValidationError):
            RankedPocket(
                rank=ranked.rank,
                pocket_id=ranked.pocket_id,
                pocket_kind=ranked.pocket_kind,
                ranking_score=ranked.ranking_score,
                score_label=invalid_label,
                components=ranked.components,
                explanation=ranked.explanation,
                provenance=ranked.provenance,
            )


def test_no_ligand_based_behavior_is_present() -> None:
    ranked = scorer().score_inputs(
        [
            ScoringInput(
                pocket_id="pocket1",
                pocket_kind="unmerged",
                literature_recall=1.0,
                fpocket_score=1.0,
                provenance="no_ligand_input",
            )
        ]
    ).ranked_pockets[0]

    assert "ligand" not in ranked.explanation.casefold()
    assert ranked.provenance == "no_ligand_input"


def scorer() -> RankingScorer:
    return RankingScorer(RankingSettings())


def component(ranked: RankedPocket, name: str) -> RankingComponent:
    return next(item for item in ranked.components if item.name == name)


def candidate(
    candidate_id: str,
    score: float | None,
    druggability: float | None,
) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(
            score=score,
            druggability_score=druggability,
            descriptor_source_artifact_id="info",
        ),
        residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
        alpha_spheres=[
            AlphaSphere(
                sphere_id=f"{candidate_id}-s1",
                center=AtomCoordinate(x=0.0, y=0.0, z=0.0),
                radius_angstrom=1.0,
            )
        ],
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
    )


def match_audit(
    fpocket_candidate: FpocketCandidate,
    *,
    recall: float,
    precision: float,
    jaccard: float,
) -> CandidatePocketMatchAudit:
    metrics = PocketMatchMetrics(
        literature_recall=recall,
        candidate_precision=precision,
        jaccard_similarity=jaccard,
        mean_residue_to_pocket_distance_angstrom=0.0,
        ranking_score=None,
        literature_residue_denominator=2,
        matched_literature_residue_count=1 if recall else 0,
        denominator_basis="successfully_mapped_residues",
        denominator_source_ids=["m1", "m2"],
    )
    match = PocketMatchResult(
        match_id=f"lit:{fpocket_candidate.candidate_id}",
        interface_mapping=InterfacePocketMapping(
            literature_pocket=literature_pocket(),
            clusters=[],
            participating_chains=["A"],
            is_resolved=True,
        ),
        fpocket_candidate=fpocket_candidate,
        contacts=[],
        metrics=metrics,
    )
    return CandidatePocketMatchAudit(
        match_result=match,
        accepted=True,
        residue_audits=[],
        evidence_completeness=1.0,
        mapping_quality=1.0,
    )


def literature_pocket() -> ExtractedLiteraturePocket:
    mention = ExtractedResidueMention(
        mention_id="m1",
        residue=ResidueIdentity(residue_name="LYS", residue_number=85),
        source_notation="Lys85",
        attributed_target="TARGET",
        confidence=1.0,
        evidence=EvidenceSpan(text="evidence", source_id="paper1"),
    )
    return ExtractedLiteraturePocket(
        pocket_id="lit",
        name="lit",
        evidence=[EvidenceSpan(text="evidence", source_id="paper1")],
        residue_mentions=[mention],
    )
