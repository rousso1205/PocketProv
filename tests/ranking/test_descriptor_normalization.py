from pathlib import Path

import pytest

from pocket_platform.config import RankingSettings
from pocket_platform.ranking.descriptor_normalization import (
    DescriptorNormalizationResult,
    NormalizedDescriptorRecord,
    normalize_fpocket_descriptors,
)
from pocket_platform.ranking.scorer import RankingScorer, ScoringInput
from pocket_platform.schemas.common import FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import FpocketCandidate, FpocketDescriptorSet


def test_bounded_0_1_descriptor_is_preserved() -> None:
    result = normalize_fpocket_descriptors([candidate("pocket1", druggability_score=0.7)])

    record = descriptor(result, "pocket1", "druggability_score")
    assert record.raw_value == 0.7
    assert record.normalized_value == 0.7
    assert record.normalization_method == "bounded_0_1"


def test_out_of_range_bounded_descriptor_is_rejected() -> None:
    with pytest.raises(ValueError, match="documented range"):
        normalize_fpocket_descriptors([candidate("pocket1", druggability_score=1.2)])


def test_unbounded_candidate_set_normalization() -> None:
    result = normalize_fpocket_descriptors(
        [
            candidate("pocket1", score=10.0),
            candidate("pocket2", score=20.0),
            candidate("pocket3", score=30.0),
        ]
    )

    assert descriptor(result, "pocket1", "score").normalized_value == 0.0
    middle = descriptor(result, "pocket2", "score")
    assert middle.normalized_value == 0.5
    assert middle.candidate_set_minimum == 10.0
    assert middle.candidate_set_maximum == 30.0
    assert descriptor(result, "pocket3", "score").normalized_value == 1.0


def test_identical_candidate_values_use_neutral_value() -> None:
    result = normalize_fpocket_descriptors(
        [
            candidate("pocket1", score=5.0),
            candidate("pocket2", score=5.0),
        ]
    )

    assert descriptor(result, "pocket1", "score").normalized_value == 0.5
    assert descriptor(result, "pocket2", "score").normalized_value == 0.5
    assert descriptor(result, "pocket1", "score").normalization_method == (
        "candidate_set_min_max_identical_values_neutral_0_5"
    )


def test_missing_values_remain_missing() -> None:
    result = normalize_fpocket_descriptors([candidate("pocket1", score=None)])

    record = descriptor(result, "pocket1", "score")
    assert record.raw_value is None
    assert record.normalized_value is None
    assert record.exclusion_reason == "missing"


def test_parsed_zero_is_valid_raw_value() -> None:
    result = normalize_fpocket_descriptors(
        [
            candidate("pocket1", score=0.0),
            candidate("pocket2", score=10.0),
        ]
    )

    record = descriptor(result, "pocket1", "score")
    assert record.raw_value == 0.0
    assert record.normalized_value == 0.0
    assert record.exclusion_reason is None


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_nan_and_infinity_are_rejected(bad_value: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        normalize_fpocket_descriptors([candidate("pocket1", score=bad_value)])


def test_output_is_deterministic_by_candidate_id_and_descriptor_order() -> None:
    result = normalize_fpocket_descriptors(
        [
            candidate("pocket2", score=2.0),
            candidate("pocket1", score=1.0),
        ]
    )

    assert [(record.candidate_id, record.descriptor_name) for record in result.records] == [
        ("pocket1", "score"),
        ("pocket1", "druggability_score"),
        ("pocket1", "volume"),
        ("pocket1", "alpha_sphere_count"),
        ("pocket1", "mean_alpha_sphere_radius"),
        ("pocket2", "score"),
        ("pocket2", "druggability_score"),
        ("pocket2", "volume"),
        ("pocket2", "alpha_sphere_count"),
        ("pocket2", "mean_alpha_sphere_radius"),
    ]


def test_scorer_consumes_normalized_values_only() -> None:
    candidates = [
        candidate("pocket1", score=10.0, druggability_score=0.2),
        candidate("pocket2", score=20.0, druggability_score=0.8),
    ]
    normalization = normalize_fpocket_descriptors(candidates)
    scorer = RankingScorer(RankingSettings())

    score_without_normalization = scorer.score_inputs([]).ranked_pockets
    assert score_without_normalization == []

    ranked = scorer.score_inputs(
        [
            scorer_input(
                "pocket1",
                normalization.normalized_value("pocket1", "score"),
                normalization.normalized_value("pocket1", "druggability_score"),
            ),
            scorer_input(
                "pocket2",
                normalization.normalized_value("pocket2", "score"),
                normalization.normalized_value("pocket2", "druggability_score"),
            ),
        ]
    ).ranked_pockets

    assert ranked[0].pocket_id == "pocket2"
    assert ranked[0].components[-2].raw_value == 1.0
    assert ranked[1].components[-2].raw_value == 0.0


def candidate(
    candidate_id: str,
    *,
    score: float | None = None,
    druggability_score: float | None = None,
    volume: float | None = None,
    alpha_sphere_count: int | None = None,
    mean_alpha_sphere_radius: float | None = None,
) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(
            score=score,
            druggability_score=druggability_score,
            volume=volume,
            alpha_sphere_count=alpha_sphere_count,
            mean_alpha_sphere_radius=mean_alpha_sphere_radius,
            descriptor_source_artifact_id=f"{candidate_id}:info",
        ),
        residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
        alpha_spheres=[],
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
    )


def descriptor(
    result: DescriptorNormalizationResult,
    candidate_id: str,
    descriptor_name: str,
) -> NormalizedDescriptorRecord:
    return next(
        record
        for record in result.records
        if record.candidate_id == candidate_id and record.descriptor_name == descriptor_name
    )


def scorer_input(
    candidate_id: str,
    score: float | None,
    druggability: float | None,
) -> ScoringInput:
    return ScoringInput(
        pocket_id=candidate_id,
        pocket_kind="unmerged",
        fpocket_score=score,
        druggability_score=druggability,
    )
