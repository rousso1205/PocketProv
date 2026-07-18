from pocket_platform.literature.residue_filter import filter_extracted_residues
from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureExtractionResult,
    PaperRelevance,
)


def extraction_with_mentions(
    mentions: list[ExtractedResidueMention],
) -> LiteratureExtractionResult:
    return LiteratureExtractionResult(
        article_id="paper-1",
        relevance=PaperRelevance(
            paper_id="paper-1",
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            confidence=0.9,
            evidence=[evidence("GSK3B inhibitor binding involves Lys85.")],
        ),
        pockets=[
            ExtractedLiteraturePocket(
                pocket_id="pocket-1",
                name="ATP pocket",
                evidence=[evidence("GSK3B inhibitor binding involves Lys85.")],
                residue_mentions=mentions,
            )
        ],
    )


def mention(
    notation: str,
    residue_name: str,
    number: int,
    text: str,
    *,
    chain_id: str | None = None,
) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=f"mention-{notation}",
        residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=number,
            chain_id=chain_id,
        ),
        source_notation=notation,
        attributed_target="GSK3B",
        confidence=0.8,
        evidence=evidence(text),
        pocket_name="ATP pocket",
    )


def evidence(text: str) -> EvidenceSpan:
    return EvidenceSpan(text=text, source_id="section-1", section_title="Results")


def rejected_reasons(notations: list[str]) -> dict[str, str]:
    result = filter_extracted_residues(
        extraction_with_mentions(
            [
                mention("His6", "HIS", 6, "The His6 tag was removed."),
                mention("P21", "PRO", 21, "The crystal belonged to space group P21."),
                mention("C-3", "CYS", 3, "The ligand atom C-3 was modeled."),
                mention("C-4'", "CYS", 4, "The C-4' group of morin was visible."),
                mention("C2", "CYS", 2, "Ligand atom C2 points toward solvent."),
                mention("N-1", "ASN", 1, "N-1 is a ligand atom position."),
            ]
        )
    )
    reasons = {item.source_notation: item.reason for item in result.rejected_mentions}
    return {notation: reasons[notation] for notation in notations}


def test_his6_rejection() -> None:
    assert rejected_reasons(["His6"])["His6"] == "expression_tag_artifact"


def test_p21_rejection() -> None:
    assert rejected_reasons(["P21"])["P21"] == "crystallographic_space_group"


def test_ligand_atom_position_rejection() -> None:
    reasons = rejected_reasons(["C-3", "C-4'", "C2", "N-1"])

    assert set(reasons.values()) == {"ligand_atom_position"}


def test_valid_residues_and_explicit_chain_retained() -> None:
    result = filter_extracted_residues(
        extraction_with_mentions(
            [
                mention("Lys85", "LYS", 85, "GSK3B inhibitor binding involves Lys85."),
                mention("Asp133", "ASP", 133, "Asp133 contacts the inhibitor."),
                mention("Val135", "VAL", 135, "Val135 lines the binding pocket."),
                mention("A:LYS85", "LYS", 85, "A:LYS85 contacts inhibitor.", chain_id="A"),
            ]
        )
    )

    assert [item.source_notation for item in result.retained_mentions] == [
        "Lys85",
        "Asp133",
        "Val135",
        "A:LYS85",
    ]
    assert result.retained_mentions[-1].residue.chain_id == "A"


def test_all_rejected_mentions_preserve_reasons_evidence_and_section() -> None:
    result = filter_extracted_residues(
        extraction_with_mentions(
            [mention("His6", "HIS", 6, "The His6 tag was removed.")]
        )
    )

    rejected = result.rejected_mentions[0]
    assert rejected.reason
    assert rejected.evidence.text == "The His6 tag was removed."
    assert rejected.evidence.section_title == "Results"


def test_unsupported_one_letter_without_binding_context_rejected() -> None:
    result = filter_extracted_residues(
        extraction_with_mentions([mention("D123", "ASP", 123, "D123 was listed in a table.")])
    )

    assert (
        result.rejected_mentions[0].reason
        == "unsupported_one_letter_residue_without_binding_context"
    )
