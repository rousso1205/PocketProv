from pathlib import Path

from pocket_platform.config import PocketMatchingSettings
from pocket_platform.matching.pocket_matcher import PocketMatcher
from pocket_platform.schemas.common import (
    AtomCoordinate,
    EvidenceSpan,
    FileArtifact,
    ResidueIdentity,
)
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet
from pocket_platform.schemas.literature import ExtractedLiteraturePocket, ExtractedResidueMention
from pocket_platform.schemas.mapping import (
    CandidateResidueMapping,
    ResolvedResidueMapping,
    SequenceAlignmentSummary,
)
from pocket_platform.structure.parser import ParsedResidueRecord, StructureParseResult


def test_candidate_metrics_recall_precision_jaccard_and_distances_are_correct() -> None:
    lys = mention("m1", "LYS", 85)
    asp = mention("m2", "ASP", 133, insertion_code="A")
    result = matcher().match(
        literature_pocket=pocket("lit1", [lys, asp]),
        residue_mappings=[
            resolved(candidate(lys, "A", "LYS", 85)),
            resolved(candidate(asp, "A", "ASP", 133, insertion_code="A")),
        ],
        structure=parse_result(
            [
                record("A", "LYS", 85, [coord(0.0, 0.0, 0.0), coord(2.0, 0.0, 0.0)]),
                record("A", "ASP", 133, [coord(10.0, 0.0, 0.0)], insertion_code="A"),
            ]
        ),
        fpocket_candidates=[
            fpocket_candidate(
                "pocket1",
                residues=[
                    ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A"),
                    ResidueIdentity(
                        residue_name="ASP",
                        residue_number=133,
                        chain_id="A",
                        insertion_code="A",
                    ),
                    ResidueIdentity(residue_name="GLY", residue_number=7, chain_id="A"),
                ],
                alpha_spheres=[
                    sphere("s1", 0.0, 0.0, 0.0, 1.0),
                    sphere("s2", 10.0, 0.0, 0.0, 1.0),
                ],
            )
        ],
    )

    audit = result.accepted_candidates[0]
    metrics = audit.match_result.metrics
    assert metrics.matched_literature_residue_count == 2
    assert metrics.literature_residue_denominator == 2
    assert metrics.literature_recall == 1.0
    assert metrics.candidate_precision == 2 / 3
    assert metrics.jaccard_similarity == 2 / 3
    assert metrics.mean_residue_to_pocket_distance_angstrom == 0.0
    assert audit.median_residue_to_pocket_distance_angstrom == 0.0
    assert audit.maximum_residue_to_pocket_distance_angstrom == 0.0
    assert audit.evidence_completeness == 1.0
    assert audit.mapping_quality == 0.8
    assert metrics.ranking_score is None


def test_ambiguous_chain_mappings_preserve_contacts_without_overcounting_recall() -> None:
    source = mention("m1", "LYS", 85)
    result = matcher().match(
        literature_pocket=pocket("lit1", [source]),
        residue_mappings=[
            ResolvedResidueMapping(
                source_mention=source,
                candidates=[
                    candidate(source, "A", "LYS", 85),
                    candidate(source, "B", "LYS", 85),
                ],
                is_ambiguous=True,
                ambiguity_reason="homomer chains",
            )
        ],
        structure=parse_result(
            [
                record("A", "LYS", 85, [coord(0.0, 0.0, 0.0)]),
                record("B", "LYS", 85, [coord(10.0, 0.0, 0.0)]),
            ]
        ),
        fpocket_candidates=[
            fpocket_candidate(
                "pocket1",
                residues=[
                    ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A"),
                    ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="B"),
                ],
                alpha_spheres=[
                    sphere("s1", 0.0, 0.0, 0.0, 1.0),
                    sphere("s2", 10.0, 0.0, 0.0, 1.0),
                ],
            )
        ],
    )

    audit = result.accepted_candidates[0]
    assert len(audit.residue_audits) == 2
    assert audit.match_result.metrics.matched_literature_residue_count == 1
    assert audit.match_result.metrics.literature_recall == 1.0


def test_interface_and_blank_chain_residue_mappings_are_handled() -> None:
    lys = mention("m1", "LYS", 85)
    gly = mention("m2", "GLY", 7)
    result = matcher().match(
        literature_pocket=pocket("lit1", [lys, gly]),
        residue_mappings=[
            resolved(candidate(lys, "A", "LYS", 85)),
            resolved(candidate(gly, "", "GLY", 7)),
        ],
        structure=parse_result(
            [
                record("A", "LYS", 85, [coord(0.0, 0.0, 0.0)]),
                record("", "GLY", 7, [coord(1.0, 0.0, 0.0)]),
            ]
        ),
        fpocket_candidates=[
            fpocket_candidate(
                "pocket1",
                residues=[
                    ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A"),
                    ResidueIdentity(residue_name="GLY", residue_number=7, chain_id=""),
                ],
                alpha_spheres=[sphere("s1", 0.0, 0.0, 0.0, 2.0)],
            )
        ],
    )

    assert result.accepted_candidates[0].match_result.metrics.literature_recall == 1.0
    contact_chain_ids = {
        contact.residue.chain_id
        for contact in result.accepted_candidates[0].match_result.contacts
    }
    assert contact_chain_ids == {
        "",
        "A",
    }


def test_zero_denominator_rejects_candidate_with_zero_recall() -> None:
    result = matcher().match(
        literature_pocket=pocket("lit1", []),
        residue_mappings=[],
        structure=parse_result([]),
        fpocket_candidates=[
            fpocket_candidate(
                "pocket1",
                residues=[],
                alpha_spheres=[sphere("s1", 0.0, 0.0, 0.0, 1.0)],
            )
        ],
    )

    audit = result.rejected_candidates[0]
    assert audit.rejection_reason == "zero_literature_residue_denominator"
    assert audit.match_result.metrics.literature_recall == 0.0
    assert result.warnings[0].code == "zero_literature_residue_denominator"


def test_candidate_with_no_alpha_spheres_is_rejected() -> None:
    source = mention("m1", "LYS", 85)
    result = matcher().match(
        literature_pocket=pocket("lit1", [source]),
        residue_mappings=[resolved(candidate(source, "A", "LYS", 85))],
        structure=parse_result([record("A", "LYS", 85, [coord(0.0, 0.0, 0.0)])]),
        fpocket_candidates=[fpocket_candidate("pocket1", residues=[], alpha_spheres=[])],
    )

    audit = result.rejected_candidates[0]
    assert audit.rejection_reason == "no_matching_literature_residues"
    assert audit.match_result.warnings[0].code == "candidate_has_no_alpha_spheres"


def test_missing_fpocket_descriptors_remain_missing() -> None:
    source = mention("m1", "LYS", 85)
    candidate_model = fpocket_candidate(
        "pocket1",
        residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
        alpha_spheres=[sphere("s1", 0.0, 0.0, 0.0, 1.0)],
        descriptors=FpocketDescriptorSet(
            descriptor_source_artifact_id="info",
            missing_descriptor_reasons={"score": "missing"},
        ),
    )

    result = matcher().match(
        literature_pocket=pocket("lit1", [source]),
        residue_mappings=[resolved(candidate(source, "A", "LYS", 85))],
        structure=parse_result([record("A", "LYS", 85, [coord(0.0, 0.0, 0.0)])]),
        fpocket_candidates=[candidate_model],
    )

    assert result.accepted_candidates[0].match_result.fpocket_candidate.descriptors.score is None


def test_deterministic_output_orders_candidates_by_id() -> None:
    source = mention("m1", "LYS", 85)
    result = matcher().match(
        literature_pocket=pocket("lit1", [source]),
        residue_mappings=[resolved(candidate(source, "A", "LYS", 85))],
        structure=parse_result([record("A", "LYS", 85, [coord(0.0, 0.0, 0.0)])]),
        fpocket_candidates=[
            fpocket_candidate("pocket2", residues=[], alpha_spheres=[]),
            fpocket_candidate(
                "pocket1",
                residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
                alpha_spheres=[sphere("s1", 0.0, 0.0, 0.0, 1.0)],
            ),
        ],
    )

    assert result.accepted_candidates[0].match_result.fpocket_candidate.candidate_id == "pocket1"
    assert result.rejected_candidates[0].match_result.fpocket_candidate.candidate_id == "pocket2"


def test_no_ligand_based_behavior_is_present() -> None:
    source = mention("m1", "LYS", 85)
    result = matcher().match(
        literature_pocket=pocket("lit1", [source]),
        residue_mappings=[resolved(candidate(source, "A", "LYS", 85))],
        structure=parse_result([record("A", "LYS", 85, [coord(100.0, 0.0, 0.0)])]),
        fpocket_candidates=[
            fpocket_candidate(
                "pocket1",
                residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
                alpha_spheres=[sphere("s1", 0.0, 0.0, 0.0, 1.0)],
            )
        ],
    )

    assert not result.accepted_candidates
    assert result.rejected_candidates[0].rejection_reason == "no_matching_literature_residues"


def matcher() -> PocketMatcher:
    return PocketMatcher(
        PocketMatchingSettings(
            residue_atom_contact_distance_angstrom=2.0,
            residue_contact_fraction=0.5,
            pocket_jaccard_threshold=0.0,
            maximum_residue_to_pocket_distance_angstrom=20.0,
        )
    )


def resolved(mapping: CandidateResidueMapping) -> ResolvedResidueMapping:
    return ResolvedResidueMapping(
        source_mention=mapping.source_mention,
        candidates=[mapping],
        selected_candidate=mapping,
    )


def candidate(
    source: ExtractedResidueMention,
    chain_id: str,
    residue_name: str,
    residue_number: int,
    insertion_code: str | None = None,
) -> CandidateResidueMapping:
    return CandidateResidueMapping(
        source_mention=source,
        mapped_residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id=chain_id,
            insertion_code=insertion_code,
        ),
        alignment=SequenceAlignmentSummary(
            target_sequence_id="TARGET",
            chain_id=chain_id,
            sequence_identity=1.0,
            coverage=1.0,
            gaps=0,
            method="test",
        ),
        confidence=0.8,
        method="test",
    )


def mention(
    mention_id: str,
    residue_name: str,
    residue_number: int,
    insertion_code: str | None = None,
) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=mention_id,
        residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            insertion_code=insertion_code,
        ),
        source_notation=f"{residue_name.title()}{residue_number}{insertion_code or ''}",
        attributed_target="TARGET",
        confidence=0.9,
        evidence=EvidenceSpan(text="Residue contacts ligand.", source_id="paper1"),
    )


def pocket(
    pocket_id: str,
    mentions: list[ExtractedResidueMention],
) -> ExtractedLiteraturePocket:
    return ExtractedLiteraturePocket(
        pocket_id=pocket_id,
        name=pocket_id,
        evidence=[EvidenceSpan(text="Pocket evidence.", source_id="paper1")],
        residue_mentions=mentions,
    )


def parse_result(records: list[ParsedResidueRecord]) -> StructureParseResult:
    return StructureParseResult(
        summary={
            "metadata": {"file_format": "pdb", "source_artifact_id": "structure"},
            "chains": [],
            "residues": [],
        },
        source_artifact=FileArtifact(
            path=Path("input/target.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
        model_ids=["1"],
        residue_records=records,
    )


def record(
    chain_id: str,
    residue_name: str,
    residue_number: int,
    atoms: list[AtomCoordinate],
    insertion_code: str | None = None,
) -> ParsedResidueRecord:
    return ParsedResidueRecord(
        model_id="1",
        identity=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id=chain_id,
            insertion_code=insertion_code,
        ),
        heavy_atom_coordinates=atoms,
        original_numbering=f"{residue_number}{insertion_code or ''}",
    )


def fpocket_candidate(
    candidate_id: str,
    residues: list[ResidueIdentity],
    alpha_spheres: list[AlphaSphere],
    descriptors: FpocketDescriptorSet | None = None,
) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=descriptors or FpocketDescriptorSet(descriptor_source_artifact_id="info"),
        residues=residues,
        alpha_spheres=alpha_spheres,
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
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
