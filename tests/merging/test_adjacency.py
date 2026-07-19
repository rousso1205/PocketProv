from pathlib import Path

import pytest

from pocket_platform.config import PocketMergingSettings
from pocket_platform.merging.adjacency import (
    evaluate_candidate_pair,
    minimum_alpha_sphere_surface_distance,
    residue_overlap_fraction,
)
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet


def test_minimum_alpha_sphere_surface_distance_uses_sphere_surfaces() -> None:
    assert minimum_alpha_sphere_surface_distance(
        [sphere("a", 0.0, radius=1.0)],
        [sphere("b", 4.0, radius=1.5)],
    ) == 1.5


def test_fragmented_kinase_like_pair_is_merge_adjacent() -> None:
    evaluation = evaluate_candidate_pair(
        candidate_a=candidate("pocket7", x=0.0, residues=[residue("A", "LYS", 85)]),
        candidate_b=candidate("pocket11", x=3.0, residues=[residue("A", "LYS", 85)]),
        settings=settings(),
        same_literature_pocket=True,
        shared_literature_evidence=["m1"],
    )

    assert evaluation.should_merge is True
    assert evaluation.minimum_sphere_distance_angstrom == 1.0
    assert evaluation.residue_overlap == 1.0
    assert "alpha_sphere_adjacency" in evaluation.criteria_passed
    assert evaluation.rejection_reason is None


def test_same_literature_pocket_but_too_far_apart_is_rejected() -> None:
    evaluation = evaluate_candidate_pair(
        candidate_a=candidate("pocket7", x=0.0, residues=[residue("A", "LYS", 85)]),
        candidate_b=candidate("pocket11", x=20.0, residues=[residue("A", "LYS", 85)]),
        settings=settings(),
        same_literature_pocket=True,
        shared_literature_evidence=["m1"],
    )

    assert evaluation.should_merge is False
    assert evaluation.rejection_reason == "alpha_sphere_separation_above_threshold"


def test_geometrically_close_but_different_literature_pockets_are_rejected() -> None:
    evaluation = evaluate_candidate_pair(
        candidate_a=candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)]),
        candidate_b=candidate("pocket2", x=3.0, residues=[residue("A", "ASP", 133)]),
        settings=settings(),
        same_literature_pocket=False,
        shared_literature_evidence=[],
    )

    assert evaluation.should_merge is False
    assert evaluation.rejection_reason == "different_literature_pockets"


def test_missing_alpha_spheres_are_rejected_without_center_fallback() -> None:
    evaluation = evaluate_candidate_pair(
        candidate_a=candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)]),
        candidate_b=candidate(
            "pocket2",
            x=0.0,
            residues=[residue("A", "LYS", 85)],
            alpha_spheres=[],
        ),
        settings=settings(),
        same_literature_pocket=True,
        shared_literature_evidence=["m1"],
    )

    assert evaluation.should_merge is False
    assert evaluation.minimum_sphere_distance_angstrom is None
    assert evaluation.rejection_reason == "candidate_lacks_usable_alpha_sphere_geometry"


def test_residue_overlap_threshold_boundary_passes() -> None:
    evaluation = evaluate_candidate_pair(
        candidate_a=candidate(
            "pocket1",
            x=0.0,
            residues=[residue("A", "LYS", 85), residue("A", "ASP", 133)],
        ),
        candidate_b=candidate(
            "pocket2",
            x=3.0,
            residues=[residue("A", "LYS", 85), residue("A", "GLY", 7)],
        ),
        settings=PocketMergingSettings(
            maximum_alpha_sphere_separation_angstrom=6.0,
            minimum_residue_overlap=0.5,
            maximum_merged_expansion_ratio=2.0,
            require_same_literature_pocket=False,
        ),
        same_literature_pocket=False,
        shared_literature_evidence=[],
    )

    assert evaluation.residue_overlap == 0.5
    assert evaluation.should_merge is True


def test_excessive_expansion_rejects_diffuse_pair() -> None:
    evaluation = evaluate_candidate_pair(
        candidate_a=candidate(
            "pocket1",
            x=0.0,
            residues=[residue("A", "LYS", 85)],
            alpha_spheres=[sphere("a1", 0.0), sphere("a2", 100.0)],
        ),
        candidate_b=candidate("pocket2", x=2.0, residues=[residue("A", "LYS", 85)]),
        settings=settings(maximum_expansion=2.0),
        same_literature_pocket=True,
        shared_literature_evidence=["m1"],
    )

    assert evaluation.should_merge is False
    assert evaluation.rejection_reason == "merged_expansion_ratio_above_threshold"


def test_duplicate_pair_candidate_ids_are_invalid() -> None:
    same_candidate = candidate("pocket1", x=0.0, residues=[residue("A", "LYS", 85)])

    with pytest.raises(ValueError, match="two distinct candidate IDs"):
        evaluate_candidate_pair(
            candidate_a=same_candidate,
            candidate_b=same_candidate,
            settings=settings(),
            same_literature_pocket=True,
        )


def test_residue_overlap_uses_full_identity() -> None:
    overlap = residue_overlap_fraction(
        candidate("pocket1", x=0.0, residues=[residue("A", "ASP", 133, "A")]),
        candidate("pocket2", x=3.0, residues=[residue("A", "ASP", 133, "B")]),
    )

    assert overlap == 0.0


def settings(maximum_expansion: float = 2.0) -> PocketMergingSettings:
    return PocketMergingSettings(
        maximum_alpha_sphere_separation_angstrom=6.0,
        minimum_residue_overlap=0.3,
        maximum_merged_expansion_ratio=maximum_expansion,
        require_same_literature_pocket=True,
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
