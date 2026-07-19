from pathlib import Path

import pytest

from pocket_platform.config import PocketMergingSettings
from pocket_platform.matching.pocket_matcher import CandidatePocketMatchAudit
from pocket_platform.matching.residue_contact import ResidueContactAudit
from pocket_platform.merging.merge_engine import MergeEngine
from pocket_platform.schemas.common import (
    AtomCoordinate,
    EvidenceSpan,
    FileArtifact,
    ResidueIdentity,
)
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet
from pocket_platform.schemas.literature import ExtractedLiteraturePocket, ExtractedResidueMention
from pocket_platform.schemas.mapping import InterfacePocketMapping
from pocket_platform.schemas.matching import (
    PocketMatchMetrics,
    PocketMatchResult,
    ResiduePocketContact,
)


def test_fragmented_kinase_like_pockets_are_merged() -> None:
    pocket7 = candidate("pocket7", x=0.0, residues=[residue("A", "LYS", 85)])
    pocket11 = candidate("pocket11", x=3.0, residues=[residue("A", "ASP", 133)])

    result = engine().merge(
        candidates=[pocket7, pocket11],
        match_audits=[
            audit(pocket7, "lit-active", matched_mentions=["m1"], denominator=["m1", "m2"]),
            audit(pocket11, "lit-active", matched_mentions=["m2"], denominator=["m1", "m2"]),
        ],
    )

    assert len(result.merged_pockets) == 1
    merged = result.merged_pockets[0]
    assert merged.merged_pocket.merge_decision.candidate_ids == ["pocket11", "pocket7"]
    assert {sphere.sphere_id for sphere in merged.union_alpha_spheres} == {
        "pocket7-s1",
        "pocket11-s1",
    }
    assert merged.merged_pocket.metrics.literature_recall == 1.0
    assert merged.merged_pocket.metrics.ranking_score is None
    assert merged.merged_pocket.merge_decision.ligand_validation_only is False


def test_adjacent_unrelated_pockets_are_rejected_and_preserved() -> None:
    pocket1 = candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)])
    pocket2 = candidate("pocket2", x=3.0, residues=[residue("A", "GLY", 7)])

    result = engine().merge(
        candidates=[pocket1, pocket2],
        match_audits=[
            audit(pocket1, "lit-a", matched_mentions=["m1"], denominator=["m1"]),
            audit(pocket2, "lit-b", matched_mentions=["m2"], denominator=["m2"]),
        ],
    )

    assert not result.merged_pockets
    assert result.rejected_proposals[0].rejection_reason == "different_literature_pockets"


def test_same_literature_pocket_too_far_apart_is_rejected() -> None:
    pocket1 = candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)])
    pocket2 = candidate("pocket2", x=20.0, residues=[residue("A", "ASP", 133)])

    result = engine().merge(
        candidates=[pocket1, pocket2],
        match_audits=[
            audit(pocket1, "lit-a", matched_mentions=["m1"], denominator=["m1", "m2"]),
            audit(pocket2, "lit-a", matched_mentions=["m2"], denominator=["m1", "m2"]),
        ],
    )

    assert not result.merged_pockets
    assert (
        result.rejected_proposals[0].rejection_reason
        == "alpha_sphere_separation_above_threshold"
    )


def test_transitive_three_component_merge_is_deterministic() -> None:
    pocket1 = candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)])
    pocket2 = candidate("pocket2", x=3.0, residues=[residue("A", "ASP", 133)])
    pocket3 = candidate("pocket3", x=6.0, residues=[residue("A", "VAL", 135)])

    result = engine(maximum_expansion=4.0).merge(
        candidates=[pocket3, pocket1, pocket2],
        match_audits=[
            audit(pocket1, "lit-a", matched_mentions=["m1"], denominator=["m1", "m2", "m3"]),
            audit(pocket2, "lit-a", matched_mentions=["m2"], denominator=["m1", "m2", "m3"]),
            audit(pocket3, "lit-a", matched_mentions=["m3"], denominator=["m1", "m2", "m3"]),
        ],
    )

    assert len(result.merged_pockets) == 1
    assert result.merged_pockets[0].merged_pocket.merge_decision.candidate_ids == [
        "pocket1",
        "pocket2",
        "pocket3",
    ]
    assert result.merged_pockets[0].merged_pocket.metrics.literature_recall == 1.0


def test_excessive_expansion_rejects_merge() -> None:
    pocket1 = candidate(
        "pocket1",
        x=0.0,
        residues=[residue("A", "LYS", 85)],
        alpha_spheres=[sphere("pocket1-s1", 0.0), sphere("pocket1-s2", 100.0)],
    )
    pocket2 = candidate("pocket2", x=2.0, residues=[residue("A", "LYS", 85)])

    result = engine(maximum_expansion=2.0).merge(
        candidates=[pocket1, pocket2],
        match_audits=[
            audit(pocket1, "lit-a", matched_mentions=["m1"], denominator=["m1"]),
            audit(pocket2, "lit-a", matched_mentions=["m1"], denominator=["m1"]),
        ],
    )

    assert not result.merged_pockets
    assert result.rejected_proposals[0].rejection_reason == "merged_expansion_ratio_above_threshold"


def test_missing_alpha_spheres_rejects_pair() -> None:
    pocket1 = candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)])
    pocket2 = candidate("pocket2", x=0.0, residues=[residue("A", "LYS", 85)], alpha_spheres=[])

    result = engine().merge(
        candidates=[pocket1, pocket2],
        match_audits=[
            audit(pocket1, "lit-a", matched_mentions=["m1"], denominator=["m1"]),
            audit(pocket2, "lit-a", matched_mentions=["m1"], denominator=["m1"]),
        ],
    )

    assert result.rejected_proposals[0].rejection_reason == (
        "candidate_lacks_usable_alpha_sphere_geometry"
    )


def test_duplicate_candidate_ids_are_rejected() -> None:
    pocket1 = candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)])
    duplicate = candidate("pocket1", x=3.0, residues=[residue("A", "ASP", 133)])

    with pytest.raises(ValueError, match="candidate IDs must be unique"):
        engine().merge(candidates=[pocket1, duplicate], match_audits=[])


def test_merged_metrics_are_recalculated_not_summed() -> None:
    pocket1 = candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)])
    pocket2 = candidate("pocket2", x=3.0, residues=[residue("A", "ASP", 133)])

    result = engine().merge(
        candidates=[pocket1, pocket2],
        match_audits=[
            audit(pocket1, "lit-a", matched_mentions=["m1"], denominator=["m1", "m2"]),
            audit(pocket2, "lit-a", matched_mentions=["m1"], denominator=["m1", "m2"]),
        ],
    )

    metrics = result.merged_pockets[0].merged_pocket.metrics
    assert metrics.matched_literature_residue_count == 1
    assert metrics.literature_residue_denominator == 2
    assert metrics.literature_recall == 0.5


def test_no_ligand_based_behavior_is_present() -> None:
    pocket1 = candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)])
    pocket2 = candidate("pocket2", x=3.0, residues=[residue("A", "ASP", 133)])

    result = engine().merge(
        candidates=[pocket1, pocket2],
        match_audits=[
            audit(pocket1, "lit-a", matched_mentions=["m1"], denominator=["m1", "m2"]),
            audit(pocket2, "lit-a", matched_mentions=["m2"], denominator=["m1", "m2"]),
        ],
    )

    assert result.merged_pockets[0].merged_pocket.merge_decision.ligand_validation_only is False


def engine(maximum_expansion: float = 2.0) -> MergeEngine:
    return MergeEngine(
        PocketMergingSettings(
            maximum_alpha_sphere_separation_angstrom=6.0,
            minimum_residue_overlap=0.3,
            maximum_merged_expansion_ratio=maximum_expansion,
            require_same_literature_pocket=True,
        )
    )


def audit(
    fpocket_candidate: FpocketCandidate,
    literature_pocket_id: str,
    *,
    matched_mentions: list[str],
    denominator: list[str],
) -> CandidatePocketMatchAudit:
    residue_audits = [
        residue_audit(mention_id, fpocket_candidate, is_match=mention_id in matched_mentions)
        for mention_id in denominator
    ]
    metrics = PocketMatchMetrics(
        literature_recall=len(matched_mentions) / len(denominator),
        candidate_precision=1.0,
        jaccard_similarity=1.0,
        mean_residue_to_pocket_distance_angstrom=0.0,
        ranking_score=None,
        literature_residue_denominator=len(denominator),
        matched_literature_residue_count=len(matched_mentions),
        denominator_basis="successfully_mapped_residues",
        denominator_source_ids=denominator,
    )
    match_result = PocketMatchResult(
        match_id=f"{literature_pocket_id}:{fpocket_candidate.candidate_id}",
        interface_mapping=InterfacePocketMapping(
            literature_pocket=literature_pocket(literature_pocket_id),
            clusters=[],
            participating_chains=["A"],
            is_resolved=True,
        ),
        fpocket_candidate=fpocket_candidate,
        contacts=[item.contact for item in residue_audits if item.is_match],
        metrics=metrics,
    )
    return CandidatePocketMatchAudit(
        match_result=match_result,
        accepted=bool(matched_mentions),
        residue_audits=residue_audits,
        evidence_completeness=1.0,
        mapping_quality=1.0,
    )


def residue_audit(
    mention_id: str,
    fpocket_candidate: FpocketCandidate,
    *,
    is_match: bool,
) -> ResidueContactAudit:
    residue_identity = (
        fpocket_candidate.residues[0]
        if fpocket_candidate.residues
        else residue("A", "LYS", 85)
    )
    return ResidueContactAudit(
        contact=ResiduePocketContact(
            residue=residue_identity,
            candidate_id=fpocket_candidate.candidate_id,
            contact_fraction=1.0 if is_match else 0.0,
            minimum_distance_angstrom=0.0 if is_match else 10.0,
        ),
        source_mention_id=mention_id,
        source_notation=mention_id,
        mapping_confidence=1.0,
        evidence_text="Residue evidence.",
        heavy_atom_count=1,
        contacting_heavy_atom_count=1 if is_match else 0,
        contacting_alpha_sphere_ids=[fpocket_candidate.alpha_spheres[0].sphere_id]
        if is_match and fpocket_candidate.alpha_spheres
        else [],
        all_atom_distances_angstrom=[0.0 if is_match else 10.0],
        is_match=is_match,
        rejection_reason=None if is_match else "no_contact",
    )


def literature_pocket(pocket_id: str) -> ExtractedLiteraturePocket:
    mention = ExtractedResidueMention(
        mention_id="m1",
        residue=residue("A", "LYS", 85),
        source_notation="Lys85",
        attributed_target="TARGET",
        confidence=0.9,
        evidence=EvidenceSpan(text="Pocket evidence.", source_id="paper1"),
    )
    return ExtractedLiteraturePocket(
        pocket_id=pocket_id,
        name=pocket_id,
        evidence=[EvidenceSpan(text="Pocket evidence.", source_id="paper1")],
        residue_mentions=[mention],
    )


def candidate(
    candidate_id: str,
    *,
    x: float,
    residues: list[ResidueIdentity],
    alpha_spheres: list[AlphaSphere] | None = None,
) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(descriptor_source_artifact_id="info"),
        residues=residues,
        alpha_spheres=(
            alpha_spheres if alpha_spheres is not None else [sphere(f"{candidate_id}-s1", x)]
        ),
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
        source_files=[
            FileArtifact(
                path=Path(f"fpocket/{candidate_id}_vert.pqr"),
                artifact_type="pqr",
                provenance="test",
            )
        ],
    )


def sphere(sphere_id: str, x: float, radius: float = 1.0) -> AlphaSphere:
    return AlphaSphere(
        sphere_id=sphere_id,
        center=AtomCoordinate(x=x, y=0.0, z=0.0, atom_name="C"),
        radius_angstrom=radius,
    )


def residue(
    chain_id: str,
    residue_name: str,
    residue_number: int,
    insertion_code: str | None = None,
) -> ResidueIdentity:
    return ResidueIdentity(
        chain_id=chain_id,
        residue_name=residue_name,
        residue_number=residue_number,
        insertion_code=insertion_code,
    )
