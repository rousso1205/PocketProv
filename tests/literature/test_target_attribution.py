import json
import logging

from pocket_platform.config import LLMSettings
from pocket_platform.literature.target_attribution import ClauseTargetAttributor
from pocket_platform.llm.fake_client import FakeLLMClient
from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureExtractionResult,
    PaperRelevance,
)


def extraction(mentions: list[ExtractedResidueMention]) -> LiteratureExtractionResult:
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
    name: str,
    number: int,
    text: str,
    *,
    attributed_target: str = "unknown",
) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=f"mention-{notation}",
        residue=ResidueIdentity(residue_name=name, residue_number=number),
        source_notation=notation,
        attributed_target=attributed_target,
        confidence=0.8,
        evidence=evidence(text),
        pocket_name="ATP pocket",
    )


def evidence(text: str) -> EvidenceSpan:
    return EvidenceSpan(text=text, source_id="section-1", section_title="Results")


def attributor(*responses: str) -> ClauseTargetAttributor:
    client = FakeLLMClient(responses) if responses else None
    return ClauseTargetAttributor(
        requested_target="GSK3B",
        target_aliases=["GSK-3β", "gsk3 beta"],
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
        llm_client=client,
    )


def test_gsk3b_versus_dapk1_comparison_sentence() -> None:
    text = (
        "The C-4' group of morin bound GSK3B interacts with Asn64, whereas "
        "compounds bound to DAPK1 interact with Glu64 and Phe162."
    )
    result = attributor().attribute_extraction(
        extraction(
            [
                mention("Asn64", "ASN", 64, text),
                mention("Glu64", "GLU", 64, text),
                mention("Phe162", "PHE", 162, text),
            ]
        )
    )

    accepted = {item.source_notation: item.attributed_target for item in result.accepted_mentions}
    rejected = {item.source_notation: item.attributed_target for item in result.rejected_mentions}
    assert accepted == {"Asn64": "GSK3B"}
    assert rejected == {"Glu64": "DAPK1", "Phe162": "DAPK1"}


def test_aliases_and_case_differences_match_requested_target() -> None:
    result = attributor().attribute_extraction(
        extraction(
            [
                mention(
                    "Lys85",
                    "LYS",
                    85,
                    "In gsk-3β, Lys85 contacts the inhibitor.",
                )
            ]
        )
    )

    assert result.accepted_mentions[0].attributed_target == "GSK3B"


def test_ambiguous_clause_with_successful_llm_verification() -> None:
    response = json.dumps(
        {
            "attributed_target": "GSK3B",
            "matches_requested_target": True,
            "confidence": 0.77,
            "reason": "The clause refers to the requested target.",
        }
    )
    result = attributor(response).attribute_extraction(
        extraction([mention("Lys85", "LYS", 85, "Lys85 contacts the inhibitor.")])
    )

    assert result.accepted_mentions[0].source_notation == "Lys85"


def test_ambiguous_clause_with_failed_verification_rejected() -> None:
    result = attributor("not json").attribute_extraction(
        extraction([mention("Lys85", "LYS", 85, "Lys85 contacts the inhibitor.")])
    )

    assert result.accepted_mentions == []
    assert result.rejected_mentions[0].reason.startswith("ambiguous_target_attribution")


def test_no_full_article_leakage_in_logs(caplog) -> None:
    secret = "FULL CLEANED ARTICLE TEXT GSK3B Lys85 DO NOT LOG"

    with caplog.at_level(logging.DEBUG):
        attributor().attribute_extraction(
            extraction([mention("Lys85", "LYS", 85, secret)])
        )

    assert secret not in caplog.text
