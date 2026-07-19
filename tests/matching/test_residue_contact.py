from pathlib import Path

from pocket_platform.config import PocketMatchingSettings
from pocket_platform.matching.residue_contact import calculate_residue_contact
from pocket_platform.schemas.common import (
    AtomCoordinate,
    EvidenceSpan,
    FileArtifact,
    ResidueIdentity,
)
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet
from pocket_platform.schemas.literature import ExtractedResidueMention
from pocket_platform.schemas.mapping import CandidateResidueMapping, SequenceAlignmentSummary


def test_full_residue_contact() -> None:
    audit = calculate_residue_contact(
        mapping=mapping("m1", "LYS", 85),
        heavy_atoms=[coord(0.0, 0.0, 0.0), coord(1.0, 0.0, 0.0)],
        candidate=fpocket_candidate([sphere("s1", 0.0, 0.0, 0.0, 1.5)]),
        settings=settings(distance=1.0, fraction=1.0),
    )

    assert audit.is_match is True
    assert audit.contact.contact_fraction == 1.0
    assert audit.contacting_heavy_atom_count == 2
    assert audit.contacting_alpha_sphere_ids == ["s1"]


def test_partial_contact_above_threshold() -> None:
    audit = calculate_residue_contact(
        mapping=mapping("m1", "LYS", 85),
        heavy_atoms=[coord(0.0, 0.0, 0.0), coord(10.0, 0.0, 0.0)],
        candidate=fpocket_candidate([sphere("s1", 0.0, 0.0, 0.0, 1.0)]),
        settings=settings(distance=1.0, fraction=0.5),
    )

    assert audit.is_match is True
    assert audit.contact.contact_fraction == 0.5


def test_partial_contact_below_threshold() -> None:
    audit = calculate_residue_contact(
        mapping=mapping("m1", "LYS", 85),
        heavy_atoms=[coord(0.0, 0.0, 0.0), coord(10.0, 0.0, 0.0)],
        candidate=fpocket_candidate([sphere("s1", 0.0, 0.0, 0.0, 1.0)]),
        settings=settings(distance=1.0, fraction=0.75),
    )

    assert audit.is_match is False
    assert audit.rejection_reason == "contact_fraction_below_threshold"


def test_no_contact() -> None:
    audit = calculate_residue_contact(
        mapping=mapping("m1", "LYS", 85),
        heavy_atoms=[coord(10.0, 0.0, 0.0)],
        candidate=fpocket_candidate([sphere("s1", 0.0, 0.0, 0.0, 1.0)]),
        settings=settings(distance=1.0, fraction=1.0),
    )

    assert audit.is_match is False
    assert audit.contact.contact_fraction == 0.0


def test_alpha_sphere_boundary_condition_is_contact() -> None:
    audit = calculate_residue_contact(
        mapping=mapping("m1", "LYS", 85),
        heavy_atoms=[coord(2.0, 0.0, 0.0)],
        candidate=fpocket_candidate([sphere("s1", 0.0, 0.0, 0.0, 1.0)]),
        settings=settings(distance=1.0, fraction=1.0),
    )

    assert audit.is_match is True
    assert audit.contact.minimum_distance_angstrom == 1.0


def test_multiple_alpha_spheres_contact_one_residue() -> None:
    audit = calculate_residue_contact(
        mapping=mapping("m1", "LYS", 85),
        heavy_atoms=[coord(0.0, 0.0, 0.0)],
        candidate=fpocket_candidate(
            [
                sphere("s1", 0.0, 0.0, 0.0, 1.0),
                sphere("s2", 0.5, 0.0, 0.0, 1.0),
            ]
        ),
        settings=settings(distance=1.0, fraction=1.0),
    )

    assert audit.is_match is True
    assert audit.contacting_alpha_sphere_ids == ["s1", "s2"]


def test_candidate_with_no_alpha_spheres_rejects_without_center_fallback() -> None:
    audit = calculate_residue_contact(
        mapping=mapping("m1", "LYS", 85),
        heavy_atoms=[coord(0.0, 0.0, 0.0)],
        candidate=fpocket_candidate([]),
        settings=settings(),
    )

    assert audit.is_match is False
    assert audit.rejection_reason == "candidate_has_no_alpha_spheres"
    assert audit.contact.minimum_distance_angstrom is None


def settings(distance: float = 2.0, fraction: float = 0.5) -> PocketMatchingSettings:
    return PocketMatchingSettings(
        residue_atom_contact_distance_angstrom=distance,
        residue_contact_fraction=fraction,
        pocket_jaccard_threshold=0.0,
        maximum_residue_to_pocket_distance_angstrom=20.0,
    )


def mapping(
    mention_id: str,
    residue_name: str,
    residue_number: int,
) -> CandidateResidueMapping:
    source = ExtractedResidueMention(
        mention_id=mention_id,
        residue=ResidueIdentity(residue_name=residue_name, residue_number=residue_number),
        source_notation=f"{residue_name.title()}{residue_number}",
        attributed_target="TARGET",
        confidence=0.9,
        evidence=EvidenceSpan(text="Residue contacts ligand.", source_id="paper1"),
    )
    return CandidateResidueMapping(
        source_mention=source,
        mapped_residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id="A",
        ),
        alignment=SequenceAlignmentSummary(
            target_sequence_id="TARGET",
            chain_id="A",
            sequence_identity=1.0,
            coverage=1.0,
            gaps=0,
            method="test",
        ),
        confidence=0.8,
        method="test",
    )


def fpocket_candidate(alpha_spheres: list[AlphaSphere]) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id="pocket1",
        descriptors=FpocketDescriptorSet(descriptor_source_artifact_id="info"),
        residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
        alpha_spheres=alpha_spheres,
        pocket_atom_file=FileArtifact(
            path=Path("fpocket/pocket1_atm.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
    )


def sphere(sphere_id: str, x: float, y: float, z: float, radius: float) -> AlphaSphere:
    return AlphaSphere(
        sphere_id=sphere_id,
        center=coord(x, y, z),
        radius_angstrom=radius,
    )


def coord(x: float, y: float, z: float) -> AtomCoordinate:
    return AtomCoordinate(x=x, y=y, z=z, atom_name="C")
