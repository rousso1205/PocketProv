from pathlib import Path

import pytest

from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet
from pocket_platform.schemas.structure import ProteinStructureSummary, StructureMetadata
from pocket_platform.structure.parser import ParsedResidueRecord, StructureParseResult
from pocket_platform.validation.grid_selection import (
    RankedPocketSelection,
    docking_box_from_grid_points,
    nearest_protein_atom_distances,
    resolve_selected_pocket_geometry,
    selected_pocket_reference,
)


def test_unmerged_selection_reference_has_one_component() -> None:
    selection = RankedPocketSelection(
        result_id="pocket-1",
        pocket_kind="unmerged",
        source_component_ids=["pocket-1"],
        chains_represented=["B", "A"],
        ranking_score=0.8,
    )

    reference = selected_pocket_reference(selection, [candidate("pocket-1", "A", 85)])

    assert reference.kind == "unmerged"
    assert reference.selected_result_id == "pocket-1"
    assert reference.source_component_ids == ["pocket-1"]
    assert reference.chain_ids == ["A", "B"]


def test_merged_selection_resolves_union_geometry() -> None:
    selection = RankedPocketSelection(
        result_id="merged-1",
        pocket_kind="merged",
        source_component_ids=["pocket-2", "pocket-1"],
        chains_represented=["A"],
        ranking_score=0.9,
    )

    geometry = resolve_selected_pocket_geometry(
        selection=selection,
        fpocket_candidates=[
            candidate("pocket-1", "A", 85),
            candidate("pocket-2", "A", 133),
        ],
        structure=structure_result(),
    )

    assert geometry.source_reference.kind == "merged"
    assert geometry.source_reference.source_component_ids == ["pocket-1", "pocket-2"]
    assert [sphere.sphere_id for sphere in geometry.alpha_spheres] == ["pocket-1-s1", "pocket-2-s1"]
    assert len(geometry.pocket_heavy_atoms) == 2
    assert len(geometry.protein_heavy_atoms) == 3


def test_unmerged_selection_with_multiple_components_is_rejected() -> None:
    with pytest.raises(ValueError, match="unmerged"):
        selected_pocket_reference(
            RankedPocketSelection(
                result_id="pocket-1",
                pocket_kind="unmerged",
                source_component_ids=["pocket-1", "pocket-2"],
                ranking_score=0.8,
            ),
            [candidate("pocket-1", "A", 85), candidate("pocket-2", "A", 133)],
        )


def test_missing_component_is_reported() -> None:
    with pytest.raises(ValueError, match="selected component not found"):
        resolve_selected_pocket_geometry(
            selection=RankedPocketSelection(
                result_id="missing",
                pocket_kind="merged",
                source_component_ids=["missing"],
                ranking_score=0.5,
            ),
            fpocket_candidates=[candidate("pocket-1", "A", 85)],
            structure=structure_result(),
        )


def test_missing_alpha_spheres_is_reported() -> None:
    empty = candidate("pocket-1", "A", 85)
    empty.alpha_spheres = []

    with pytest.raises(ValueError, match="no alpha spheres"):
        resolve_selected_pocket_geometry(
            selection=RankedPocketSelection(
                result_id="pocket-1",
                pocket_kind="unmerged",
                source_component_ids=["pocket-1"],
                ranking_score=0.5,
            ),
            fpocket_candidates=[empty],
            structure=structure_result(),
        )


def test_docking_box_and_nearest_distances_are_deterministic() -> None:
    points = [
        AtomCoordinate(x=0.0, y=0.0, z=0.0),
        AtomCoordinate(x=2.0, y=2.0, z=2.0),
    ]
    atoms = [AtomCoordinate(x=0.0, y=0.0, z=1.0), AtomCoordinate(x=4.0, y=4.0, z=4.0)]

    box = docking_box_from_grid_points(points, grid_spacing_angstrom=1.5)
    nearest = nearest_protein_atom_distances(points, atoms)

    assert box.center_x == 1.0
    assert box.size_z == 2.0
    assert nearest == (1.0, 3.0)


def test_docking_box_rejects_empty_or_flat_points() -> None:
    with pytest.raises(ValueError, match="empty"):
        docking_box_from_grid_points([], grid_spacing_angstrom=1.5)

    with pytest.raises(ValueError, match="non-positive"):
        docking_box_from_grid_points(
            [
                AtomCoordinate(x=0.0, y=0.0, z=0.0),
                AtomCoordinate(x=1.0, y=0.0, z=0.0),
            ],
            grid_spacing_angstrom=1.5,
        )


def candidate(candidate_id: str, chain_id: str, residue_number: int) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(descriptor_source_artifact_id="info"),
        residues=[
            ResidueIdentity(
                residue_name="LYS" if residue_number == 85 else "ASP",
                residue_number=residue_number,
                chain_id=chain_id,
            )
        ],
        alpha_spheres=[
            AlphaSphere(
                sphere_id=f"{candidate_id}-s1",
                center=AtomCoordinate(x=float(residue_number), y=0.0, z=0.0),
                radius_angstrom=1.5,
            )
        ],
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
    )


def structure_result() -> StructureParseResult:
    return StructureParseResult(
        summary=ProteinStructureSummary(
            metadata=StructureMetadata(file_format="pdb", source_artifact_id="structure:test"),
            chains=[],
            residues=[],
            hetero_compounds=[],
        ),
        source_artifact=FileArtifact(
            path=Path("input/test.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
        model_ids=["1"],
        residue_records=[
            residue_record("LYS", 85, "A"),
            residue_record("ASP", 133, "A"),
            residue_record("VAL", 135, "A"),
        ],
    )


def residue_record(name: str, number: int, chain_id: str) -> ParsedResidueRecord:
    return ParsedResidueRecord(
        model_id="1",
        identity=ResidueIdentity(residue_name=name, residue_number=number, chain_id=chain_id),
        heavy_atom_coordinates=[AtomCoordinate(x=float(number), y=1.0, z=0.0)],
        original_numbering=str(number),
    )
