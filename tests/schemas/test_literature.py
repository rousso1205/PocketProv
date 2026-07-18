import pytest
from pydantic import ValidationError

from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import (
    ExtractedResidueMention,
    LiteratureRefinementResult,
    PaperRelevance,
    RejectedResidueMention,
)


def evidence() -> EvidenceSpan:
    return EvidenceSpan(text="GSK3B Lys85 contacts morin.", source_id="paper1")


def test_confidence_must_be_between_zero_and_one() -> None:
    with pytest.raises(ValidationError):
        PaperRelevance(
            paper_id="paper1",
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            confidence=1.2,
        )


def test_accepted_residue_requires_evidence() -> None:
    mention = ExtractedResidueMention(
        mention_id="m1",
        residue=ResidueIdentity(residue_name="LYS", residue_number=85),
        source_notation="Lys85",
        attributed_target="GSK3B",
        confidence=0.9,
        evidence=evidence(),
    )

    assert mention.evidence.text


def test_rejected_mention_requires_reason() -> None:
    with pytest.raises(ValidationError):
        RejectedResidueMention(
            mention_id="r1",
            source_notation="His6",
            evidence=evidence(),
            reason="",
        )


def test_refinement_rejects_accepted_comparison_protein_mentions() -> None:
    accepted = ExtractedResidueMention(
        mention_id="m1",
        residue=ResidueIdentity(residue_name="GLU", residue_number=64),
        source_notation="Glu64",
        attributed_target="DAPK1",
        confidence=0.9,
        evidence=evidence(),
    )

    with pytest.raises(ValidationError):
        LiteratureRefinementResult(
            article_id="paper1",
            requested_target="GSK3B",
            target_aliases=["GSK-3B"],
            accepted_mentions=[accepted],
        )


def test_refinement_allows_rejected_comparison_protein_mentions() -> None:
    accepted = ExtractedResidueMention(
        mention_id="m1",
        residue=ResidueIdentity(residue_name="ASN", residue_number=64),
        source_notation="Asn64",
        attributed_target="GSK3B",
        confidence=0.9,
        evidence=evidence(),
    )
    rejected_glu = RejectedResidueMention(
        mention_id="r1",
        source_notation="Glu64",
        normalized_residue=ResidueIdentity(residue_name="GLU", residue_number=64),
        evidence=EvidenceSpan(text="DAPK1 Glu64 contacts morin.", source_id="paper1"),
        reason="attributed_to_comparison_protein",
        attributed_target="DAPK1",
    )
    rejected_phe = RejectedResidueMention(
        mention_id="r2",
        source_notation="Phe162",
        normalized_residue=ResidueIdentity(residue_name="PHE", residue_number=162),
        evidence=EvidenceSpan(text="DAPK1 Phe162 contacts morin.", source_id="paper1"),
        reason="attributed_to_comparison_protein",
        attributed_target="DAPK1",
    )

    result = LiteratureRefinementResult(
        article_id="paper1",
        requested_target="GSK3B",
        target_aliases=["GSK-3B"],
        accepted_mentions=[accepted],
        rejected_mentions=[rejected_glu, rejected_phe],
    )

    assert len(result.accepted_mentions) == 1
    assert len(result.rejected_mentions) == 2
