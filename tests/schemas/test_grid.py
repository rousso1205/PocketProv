from pathlib import Path

import pytest
from pydantic import ValidationError

from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet
from pocket_platform.schemas.grid import (
    GridGenerationResult,
    GridPoint,
    GridSpecification,
    SelectedPocketReference,
)
from pocket_platform.schemas.matching import MergeDecision, MergedPocket, PocketMatchMetrics


def test_valid_unmerged_reference() -> None:
    reference = SelectedPocketReference(
        kind="unmerged",
        selected_result_id="pocket7",
        source_component_ids=["pocket7"],
        chain_ids=["B", "A"],
        source_files=[artifact("fpocket/pocket7_atm.pdb")],
    )

    assert reference.kind == "unmerged"
    assert reference.source_component_ids == ["pocket7"]
    assert reference.chain_ids == ["A", "B"]


def test_valid_merged_reference() -> None:
    reference = SelectedPocketReference(
        kind="merged",
        selected_result_id="merged_pocket7_pocket11",
        source_component_ids=["pocket11", "pocket7"],
        chain_ids=["B", "A"],
    )

    assert reference.source_component_ids == ["pocket11", "pocket7"]
    assert reference.chain_ids == ["A", "B"]


def test_unmerged_reference_with_multiple_components_is_rejected() -> None:
    with pytest.raises(ValidationError):
        SelectedPocketReference(
            kind="unmerged",
            selected_result_id="pocket7",
            source_component_ids=["pocket7", "pocket11"],
        )


def test_empty_selected_reference_ids_are_rejected() -> None:
    with pytest.raises(ValidationError):
        SelectedPocketReference(
            kind="merged",
            selected_result_id="",
            source_component_ids=["pocket7"],
        )
    with pytest.raises(ValidationError):
        SelectedPocketReference(
            kind="merged",
            selected_result_id="merged1",
            source_component_ids=[""],
        )


def test_grid_generation_result_accepts_unmerged_source() -> None:
    result = grid_result(
        SelectedPocketReference(
            kind="unmerged",
            selected_result_id="pocket7",
            source_component_ids=["pocket7"],
        )
    )

    assert result.source_pocket.kind == "unmerged"


def test_grid_generation_result_accepts_merged_source() -> None:
    result = grid_result(
        SelectedPocketReference(
            kind="merged",
            selected_result_id="merged1",
            source_component_ids=["pocket7", "pocket11"],
        )
    )

    assert result.source_pocket.kind == "merged"


def test_legacy_merged_source_payload_migrates_to_reference() -> None:
    legacy = merged_pocket().model_dump(mode="json")
    result = GridGenerationResult.model_validate(
        {
            "grid_id": "grid1",
            "specification": {"spacing_angstrom": 1.5},
            "source_pocket": legacy,
            "points": [],
            "grid_artifact": artifact("grid/grid1.xyz").model_dump(mode="json"),
        }
    )

    assert result.source_pocket.kind == "merged"
    assert result.source_pocket.selected_result_id == "merged1"
    assert result.source_pocket.source_component_ids == ["pocket11", "pocket7"]
    assert result.source_pocket.chain_ids == ["A", "B"]
    assert result.source_pocket.provenance == "legacy_merged_pocket_source_migrated"


def test_grid_result_json_round_trip_preserves_reference() -> None:
    result = grid_result(
        SelectedPocketReference(
            kind="unmerged",
            selected_result_id="pocket7",
            source_component_ids=["pocket7"],
            chain_ids=["A"],
        )
    )

    restored = GridGenerationResult.model_validate_json(result.model_dump_json())

    assert restored == result
    assert isinstance(restored.source_pocket, SelectedPocketReference)


def test_grid_result_does_not_require_fake_merge_object_for_unmerged_source() -> None:
    result = grid_result(
        SelectedPocketReference(
            kind="unmerged",
            selected_result_id="pocket7",
            source_component_ids=["pocket7"],
        )
    )

    assert isinstance(result.source_pocket, SelectedPocketReference)
    assert not isinstance(result.source_pocket, MergedPocket)


def grid_result(source_pocket: SelectedPocketReference) -> GridGenerationResult:
    return GridGenerationResult(
        grid_id="grid1",
        specification=GridSpecification(spacing_angstrom=1.5),
        source_pocket=source_pocket,
        points=[
            GridPoint(
                coordinate=AtomCoordinate(x=0.0, y=0.0, z=0.0),
                source_alpha_sphere_id="s1",
            )
        ],
        grid_artifact=artifact("grid/grid1.xyz"),
    )


def merged_pocket() -> MergedPocket:
    candidates = [candidate("pocket7", "B"), candidate("pocket11", "A")]
    return MergedPocket(
        merged_id="merged1",
        component_candidates=candidates,
        merge_decision=MergeDecision(
            decision_id="merge1",
            candidate_ids=["pocket7", "pocket11"],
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


def candidate(candidate_id: str, chain_id: str) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(descriptor_source_artifact_id="info"),
        residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id=chain_id)],
        alpha_spheres=[
            AlphaSphere(
                sphere_id=f"{candidate_id}:s1",
                center=AtomCoordinate(x=0.0, y=0.0, z=0.0),
                radius_angstrom=1.0,
            )
        ],
        pocket_atom_file=artifact(f"fpocket/{candidate_id}_atm.pdb"),
    )


def artifact(path: str) -> FileArtifact:
    return FileArtifact(path=Path(path), artifact_type="test", provenance="test")
