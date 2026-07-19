from pocket_platform.config import SequenceMappingSettings
from pocket_platform.mapping.sequence_mapper import SequenceMapper
from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import ExtractedResidueMention
from pocket_platform.schemas.structure import (
    ChainSequence,
    ProteinStructureSummary,
    StructureMetadata,
    StructureResidue,
)
from pocket_platform.structure.parser import ParsedResidueRecord, StructureParseResult


def mention(
    residue_name: str,
    residue_number: int,
    *,
    chain_id: str | None = None,
    insertion_code: str | None = None,
    mention_id: str | None = None,
) -> ExtractedResidueMention:
    notation = f"{residue_name.title()}{residue_number}{insertion_code or ''}"
    return ExtractedResidueMention(
        mention_id=mention_id or notation,
        residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id=chain_id,
            insertion_code=insertion_code,
        ),
        source_notation=notation,
        attributed_target="TARGET",
        confidence=0.9,
        evidence=EvidenceSpan(text=f"{notation} contacts ligand.", source_id="paper1"),
    )


def structure_summary(
    chain_specs: dict[str, list[tuple[str, int, str | None]]],
) -> ProteinStructureSummary:
    chains: list[ChainSequence] = []
    residues: list[StructureResidue] = []
    for chain_id, residue_specs in chain_specs.items():
        chains.append(
            ChainSequence(
                chain_id=chain_id,
                sequence="".join(_one_letter(residue_name) for residue_name, _, _ in residue_specs),
            )
        )
        for residue_name, residue_number, insertion_code in residue_specs:
            residues.append(
                StructureResidue(
                    identity=ResidueIdentity(
                        residue_name=residue_name,
                        residue_number=residue_number,
                        chain_id=chain_id,
                        insertion_code=insertion_code,
                    ),
                    atom_count=1,
                )
            )
    return ProteinStructureSummary(
        metadata=StructureMetadata(
            structure_id="test",
            file_format="pdb",
            source_artifact_id="structure",
        ),
        chains=chains,
        residues=residues,
    )


def parse_result(summary: ProteinStructureSummary) -> StructureParseResult:
    return StructureParseResult(
        summary=summary,
        source_artifact={
            "path": "input/test.pdb",
            "artifact_type": "pdb",
            "provenance": "test",
            "artifact_id": "structure",
        },
        model_ids=["1"],
        residue_records=[
            ParsedResidueRecord(
                model_id="1",
                identity=residue.identity,
                original_numbering=(
                    f"{residue.identity.residue_number}{residue.identity.insertion_code or ''}"
                ),
            )
            for residue in summary.residues
        ],
    )


def mapper(
    identity: float = 0.6,
    coverage: float = 0.6,
) -> SequenceMapper:
    return SequenceMapper(
        SequenceMappingSettings(
            minimum_sequence_identity=identity,
            minimum_sequence_coverage=coverage,
        )
    )


def test_exact_sequence_match_selects_single_chain_candidate() -> None:
    summary = structure_summary({"A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)]})

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2)],
        structure=summary,
    )

    resolved = result.mapping_result.residue_mappings[0]
    assert resolved.selected_candidate is not None
    assert resolved.selected_candidate.mapped_residue.chain_id == "A"
    assert resolved.selected_candidate.mapped_residue.residue_number == 2
    assert result.chain_audits[0].sequence_identity == 1.0


def test_numbering_shift_maps_by_sequence_correspondence() -> None:
    summary = structure_summary(
        {"A": [("ALA", 101, None), ("LYS", 102, None), ("ASP", 103, None)]}
    )

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2)],
        structure=summary,
    )

    candidate = result.mapping_result.residue_mappings[0].selected_candidate
    assert candidate is not None
    assert candidate.mapped_residue.residue_number == 102


def test_insertion_code_133a_survives_mapping() -> None:
    summary = structure_summary({"A": [("ALA", 132, None), ("ASP", 133, "A")]})

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AD",
        refined_mentions=[mention("ASP", 2, mention_id="m-asp")],
        structure=summary,
    )

    candidate = result.mapping_result.residue_mappings[0].selected_candidate
    assert candidate is not None
    assert candidate.mapped_residue.residue_number == 133
    assert candidate.mapped_residue.insertion_code == "A"


def test_deletion_in_structure_leaves_residue_unmatched() -> None:
    summary = structure_summary({"A": [("ALA", 1, None), ("ASP", 3, None)]})

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2, mention_id="m-lys")],
        structure=summary,
    )

    assert not result.mapping_result.residue_mappings
    assert result.unmatched_mentions[0].mention_id == "m-lys"
    assert result.residue_attempts[0].reason == (
        "literature residue aligns to a deletion or outside the target sequence"
    )


def test_insertion_in_structure_maps_to_shifted_chain_position() -> None:
    summary = structure_summary({"A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)]})

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AD",
        refined_mentions=[mention("ASP", 2)],
        structure=summary,
    )

    candidate = result.mapping_result.residue_mappings[0].selected_candidate
    assert candidate is not None
    assert candidate.mapped_residue.residue_number == 3


def test_engineered_mutation_is_mapped_but_marked_substituted() -> None:
    summary = structure_summary({"A": [("ALA", 1, None), ("ARG", 2, None), ("ASP", 3, None)]})

    result = mapper(identity=0.6).map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2)],
        structure=summary,
    )

    candidate = result.mapping_result.residue_mappings[0].selected_candidate
    assert candidate is not None
    assert candidate.mapped_residue.residue_name == "ARG"
    assert candidate.method == "sequence_alignment_substituted_residue"
    assert result.residue_attempts[0].status == "substituted"


def test_residue_name_mismatch_is_recorded_even_when_chain_sequence_matches() -> None:
    summary = structure_summary({"A": [("ALA", 1, None), ("ARG", 2, None), ("ASP", 3, None)]})
    summary.chains[0].sequence = "AKD"

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2)],
        structure=summary,
    )

    assert result.residue_attempts[0].reason == "substituted_or_residue_name_mismatch"
    mapped_residue = result.mapping_result.residue_mappings[0].candidates[0].mapped_residue
    assert mapped_residue.residue_name == "ARG"


def test_identical_homomer_chains_are_preserved_as_ambiguous_candidates() -> None:
    summary = structure_summary(
        {
            "A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)],
            "B": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)],
        }
    )

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2)],
        structure=parse_result(summary),
    )

    resolved = result.mapping_result.residue_mappings[0]
    assert resolved.is_ambiguous
    assert resolved.selected_candidate is None
    assert {candidate.mapped_residue.chain_id for candidate in resolved.candidates} == {"A", "B"}


def test_asymmetric_chain_below_threshold_is_rejected() -> None:
    summary = structure_summary(
        {
            "A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)],
            "C": [("GLY", 1, None), ("GLY", 2, None), ("GLY", 3, None)],
        }
    )

    result = mapper(identity=0.8).map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2)],
        structure=summary,
    )

    rejected = next(audit for audit in result.chain_audits if audit.chain_id == "C")
    assert rejected.accepted is False
    assert rejected.reason == "sequence_identity_below_threshold"
    resolved = result.mapping_result.residue_mappings[0]
    assert len(resolved.candidates) == 1
    assert resolved.selected_candidate is not None


def test_threshold_rejection_prevents_mapping() -> None:
    summary = structure_summary({"A": [("ALA", 1, None), ("ARG", 2, None), ("ASP", 3, None)]})

    result = mapper(identity=0.95).map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2)],
        structure=summary,
    )

    assert result.chain_audits[0].accepted is False
    assert not result.mapping_result.residue_mappings
    assert result.unmatched_mentions


def test_absent_target_sequence_uses_explicit_direct_numbering_fallback() -> None:
    summary = structure_summary({"A": [("ALA", 1, None), ("LYS", 85, None)]})

    result = mapper().map_residues(
        requested_target="TARGET",
        refined_mentions=[mention("LYS", 85)],
        structure=summary,
    )

    candidate = result.mapping_result.residue_mappings[0].selected_candidate
    assert candidate is not None
    assert candidate.method == "direct_numbering_without_target_sequence"
    assert any(warning.code == "target_sequence_absent" for warning in result.warnings)


def test_unresolved_residue_is_reported_without_mapping() -> None:
    summary = structure_summary({"A": [("ALA", 1, None), ("LYS", 2, None)]})

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("ASP", 3, mention_id="missing")],
        structure=summary,
    )

    assert not result.mapping_result.residue_mappings
    assert result.unmatched_mentions[0].mention_id == "missing"
    assert any(warning.code == "unmatched_residue" for warning in result.warnings)


def test_explicit_chain_from_literature_restricts_candidates() -> None:
    summary = structure_summary(
        {
            "A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)],
            "B": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)],
        }
    )

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2, chain_id="B")],
        structure=summary,
    )

    resolved = result.mapping_result.residue_mappings[0]
    assert resolved.is_ambiguous is False
    assert resolved.selected_candidate is not None
    assert resolved.selected_candidate.mapped_residue.chain_id == "B"


def test_chain_absent_in_literature_preserves_all_compatible_candidates() -> None:
    summary = structure_summary(
        {
            "A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)],
            "B": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)],
        }
    )

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2)],
        structure=summary,
    )

    resolved = result.mapping_result.residue_mappings[0]
    assert resolved.is_ambiguous is True
    assert len(resolved.candidates) == 2


def test_no_silent_ambiguity_resolution_for_near_equivalent_chains() -> None:
    summary = structure_summary(
        {
            "A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)],
            "B": [("ALA", 10, None), ("LYS", 20, None), ("ASP", 30, None)],
        }
    )

    result = mapper().map_residues(
        requested_target="TARGET",
        target_sequence="AKD",
        refined_mentions=[mention("LYS", 2)],
        structure=summary,
    )

    resolved = result.mapping_result.residue_mappings[0]
    assert resolved.is_ambiguous
    assert resolved.selected_candidate is None
    assert {candidate.mapped_residue.residue_number for candidate in resolved.candidates} == {2, 20}


def _one_letter(residue_name: str) -> str:
    return {
        "ALA": "A",
        "ARG": "R",
        "ASP": "D",
        "GLY": "G",
        "LYS": "K",
    }[residue_name]
