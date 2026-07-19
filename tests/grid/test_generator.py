from pathlib import Path

import pytest

from pocket_platform.config import GridSettings
from pocket_platform.grid.generator import (
    build_bounding_box,
    estimate_grid_point_count,
    filter_points_inside_alpha_spheres,
    generate_pocket_grid,
)
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet
from pocket_platform.schemas.grid import GridPoint
from pocket_platform.schemas.matching import MergeDecision, MergedPocket, PocketMatchMetrics


def test_single_alpha_sphere_generates_boundary_points() -> None:
    audit = generate_pocket_grid(
        grid_id="grid1",
        source_pocket=source_pocket(),
        alpha_spheres=[sphere("s1", 0.0, 0.0, 0.0, 1.0)],
        pocket_heavy_atoms=[],
        protein_heavy_atoms=[],
        settings=settings(spacing=1.0, hull=False, steric=False),
    )

    assert audit.raw_grid_point_count == 27
    assert audit.sphere_filtered_count == 7
    assert audit.final_point_count == 7
    assert audit.approximate_volume_angstrom3 == 7.0
    assert audit.result.points[0].coordinate == AtomCoordinate(x=-1.0, y=0.0, z=0.0, atom_name="GP")


def test_overlapping_alpha_spheres_are_supported() -> None:
    points = [
        GridPoint(coordinate=AtomCoordinate(x=0.0, y=0.0, z=0.0)),
        GridPoint(coordinate=AtomCoordinate(x=1.0, y=0.0, z=0.0)),
    ]

    retained = filter_points_inside_alpha_spheres(
        points,
        [
            sphere("s2", 1.0, 0.0, 0.0, 1.0),
            sphere("s1", 0.0, 0.0, 0.0, 1.0),
        ],
    )

    assert [point.source_alpha_sphere_id for point in retained] == ["s1", "s1"]


def test_grid_ordering_is_deterministic() -> None:
    audit = generate_pocket_grid(
        grid_id="grid1",
        source_pocket=source_pocket(),
        alpha_spheres=[sphere("s1", 0.0, 0.0, 0.0, 1.0)],
        pocket_heavy_atoms=[],
        protein_heavy_atoms=[],
        settings=settings(spacing=1.0, hull=False, steric=False),
    )

    coordinates = [(p.coordinate.x, p.coordinate.y, p.coordinate.z) for p in audit.result.points]
    assert coordinates == sorted(coordinates)


def test_default_spacing_is_1_5_angstrom() -> None:
    assert GridSettings().grid_spacing_angstrom == 1.5


def test_invalid_spacing_is_rejected() -> None:
    box = build_bounding_box([sphere("s1", 0.0, 0.0, 0.0, 1.0)], [])

    with pytest.raises(ValueError, match="spacing"):
        estimate_grid_point_count(box, 0.0)


def test_maximum_point_limit_is_enforced_before_allocation() -> None:
    with pytest.raises(ValueError, match="exceeding maximum"):
        generate_pocket_grid(
            grid_id="grid1",
            source_pocket=source_pocket(),
            alpha_spheres=[sphere("s1", 0.0, 0.0, 0.0, 10.0)],
            pocket_heavy_atoms=[],
            protein_heavy_atoms=[],
            settings=GridSettings(
                grid_spacing_angstrom=0.5,
                convex_hull_enabled=False,
                van_der_waals_clash_filtering_enabled=False,
                maximum_grid_points=10,
            ),
        )


def test_point_exactly_on_sphere_boundary_is_retained() -> None:
    retained = filter_points_inside_alpha_spheres(
        [GridPoint(coordinate=AtomCoordinate(x=1.0, y=0.0, z=0.0))],
        [sphere("s1", 0.0, 0.0, 0.0, 1.0)],
    )

    assert len(retained) == 1


def test_empty_final_grid_is_reported_after_steric_filter() -> None:
    audit = generate_pocket_grid(
        grid_id="grid1",
        source_pocket=source_pocket(),
        alpha_spheres=[sphere("s1", 0.0, 0.0, 0.0, 1.0)],
        pocket_heavy_atoms=[],
        protein_heavy_atoms=[AtomCoordinate(x=0.0, y=0.0, z=0.0, element="C")],
        settings=settings(spacing=1.0, hull=False, steric=True),
    )

    assert audit.sphere_filtered_count == 7
    assert audit.final_point_count == 0
    assert audit.result.removed_by_protein_clash == 7


def settings(spacing: float, hull: bool, steric: bool) -> GridSettings:
    return GridSettings(
        grid_spacing_angstrom=spacing,
        convex_hull_enabled=hull,
        van_der_waals_clash_filtering_enabled=steric,
        maximum_grid_points=10_000,
    )


def sphere(sphere_id: str, x: float, y: float, z: float, radius: float) -> AlphaSphere:
    return AlphaSphere(
        sphere_id=sphere_id,
        center=AtomCoordinate(x=x, y=y, z=z),
        radius_angstrom=radius,
    )


def source_pocket() -> MergedPocket:
    candidates = [candidate("pocket1"), candidate("pocket2")]
    return MergedPocket(
        merged_id="merged1",
        component_candidates=candidates,
        merge_decision=MergeDecision(
            decision_id="merge1",
            candidate_ids=["pocket1", "pocket2"],
            should_merge=True,
            reason="test",
            spatially_adjacent=True,
            same_literature_pocket=True,
        ),
        metrics=PocketMatchMetrics(
            literature_recall=0.0,
            literature_residue_denominator=0,
            matched_literature_residue_count=0,
            denominator_basis="successfully_mapped_residues",
        ),
    )


def candidate(candidate_id: str) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(descriptor_source_artifact_id="info"),
        residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
        alpha_spheres=[],
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
    )
