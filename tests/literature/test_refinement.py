import json
import logging

import pytest

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.literature.refinement import LiteratureRefinementStage
from pocket_platform.llm.fake_client import FakeLLMClient
from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureExtractionResult,
    PaperRelevance,
    RejectedResidueMention,
    StructuredArticle,
    StructuredSection,
)


def article(text: str = "GSK3B pocket text.") -> StructuredArticle:
    return StructuredArticle(
        metadata={"paper_id": "paper-1", "title": "Refinement article"},
        sections=[StructuredSection(section_id="section-1", title="Results", text=text)],
        source_artifact_id="grobid:tei:1",
    )


def relevance() -> PaperRelevance:
    return PaperRelevance(
        paper_id="paper-1",
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        confidence=0.9,
        evidence=[evidence_span("GSK3B inhibitor contacts Lys85.")],
    )


def extraction(
    pockets: list[ExtractedLiteraturePocket] | None = None,
) -> LiteratureExtractionResult:
    return LiteratureExtractionResult(
        article_id="paper-1",
        relevance=relevance(),
        pockets=pockets or [pocket("pocket-1", "ATP pocket", [mention("Lys85", "LYS", 85)])],
    )


def pocket(
    pocket_id: str,
    name: str,
    mentions: list[ExtractedResidueMention],
    *,
    description: str | None = None,
) -> ExtractedLiteraturePocket:
    return ExtractedLiteraturePocket(
        pocket_id=pocket_id,
        name=name,
        description=description,
        evidence=[evidence_span(f"{name} is described.")],
        residue_mentions=mentions,
    )


def mention(
    notation: str,
    name: str,
    number: int,
    *,
    chain_id: str | None = None,
    target: str = "GSK3B",
) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=f"mention-{notation}",
        residue=ResidueIdentity(residue_name=name, residue_number=number, chain_id=chain_id),
        source_notation=notation,
        attributed_target=target,
        confidence=0.85,
        evidence=evidence_span(f"{notation} contacts the inhibitor."),
        pocket_name="ATP pocket",
    )


def rejected(notation: str, reason: str = "comparison_protein_residue") -> RejectedResidueMention:
    return RejectedResidueMention(
        mention_id=f"rejected-{notation}",
        source_notation=notation,
        normalized_residue=None,
        evidence=evidence_span(f"{notation} was rejected."),
        reason=reason,
        attributed_target="DAPK1" if "Glu" in notation else None,
    )


def evidence_span(text: str) -> EvidenceSpan:
    return EvidenceSpan(text=text, source_id="section-1", section_title="Results")


def payload(
    *,
    accepted: list[ExtractedResidueMention],
    rejected_mentions: list[RejectedResidueMention],
    pockets: list[ExtractedLiteraturePocket],
    change_type: str = "residue_removed",
    description: str = "changed",
) -> str:
    return json.dumps(
        {
            "refinement": {
                "article_id": "paper-1",
                "requested_target": "GSK3B",
                "target_aliases": ["GSK-3β"],
                "accepted_mentions": [item.model_dump(mode="json") for item in accepted],
                "rejected_mentions": [item.model_dump(mode="json") for item in rejected_mentions],
                "literature_pockets": [item.model_dump(mode="json") for item in pockets],
            },
            "change_log": [
                {
                    "change_type": change_type,
                    "description": description,
                    "related_id": "pocket-1",
                }
            ],
        }
    )


def stage(*responses: str) -> LiteratureRefinementStage:
    return LiteratureRefinementStage(
        llm_client=FakeLLMClient(responses),
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    )


def run_refinement(
    refiner: LiteratureRefinementStage,
    response_extraction=None,
    accepted=None,
    rejected_items=None,
):
    accepted_mentions = accepted or [mention("Lys85", "LYS", 85)]
    rejected_mentions = rejected_items or [rejected("Glu64")]
    return refiner.refine(
        requested_target="GSK3B",
        article=article(),
        extraction=response_extraction or extraction(),
        accepted_mentions=accepted_mentions,
        rejected_mentions=rejected_mentions,
        target_aliases=["GSK-3β"],
    )


def test_unsupported_residue_removed() -> None:
    removed = rejected("Foo999", "unsupported_residue_removed")
    refiner = stage(
        payload(
            accepted=[mention("Lys85", "LYS", 85)],
            rejected_mentions=[rejected("Glu64"), removed],
            pockets=[pocket("pocket-1", "ATP pocket", [mention("Lys85", "LYS", 85)])],
            change_type="residue_removed",
        )
    )

    result = run_refinement(refiner)

    assert {item.source_notation for item in result.rejected_mentions} == {"Glu64", "Foo999"}
    assert refiner.change_log[0].change_type == "residue_removed"


def test_explicitly_stated_missed_residue_added() -> None:
    added = mention("Asp133", "ASP", 133)
    refiner = stage(
        payload(
            accepted=[mention("Lys85", "LYS", 85), added],
            rejected_mentions=[rejected("Glu64")],
            pockets=[pocket("pocket-1", "ATP pocket", [mention("Lys85", "LYS", 85), added])],
            change_type="residue_added",
        )
    )

    result = run_refinement(refiner)

    assert "Asp133" in {item.source_notation for item in result.accepted_mentions}
    assert refiner.change_log[0].change_type == "residue_added"


def test_duplicate_pocket_descriptions_merged() -> None:
    merged_pocket = pocket(
        "pocket-merged",
        "ATP pocket",
        [mention("Lys85", "LYS", 85), mention("Asp133", "ASP", 133)],
    )
    refiner = stage(
        payload(
            accepted=merged_pocket.residue_mentions,
            rejected_mentions=[rejected("Glu64")],
            pockets=[merged_pocket],
            change_type="duplicate_pocket_merged",
        )
    )

    result = run_refinement(refiner)

    assert len(result.literature_pockets) == 1
    assert refiner.change_log[0].change_type == "duplicate_pocket_merged"


def test_two_distinct_pockets_remain_separate() -> None:
    pockets = [
        pocket("pocket-1", "ATP pocket", [mention("Lys85", "LYS", 85)]),
        pocket("pocket-2", "Allosteric pocket", [mention("Val135", "VAL", 135)]),
    ]
    refiner = stage(
        payload(
            accepted=[mention("Lys85", "LYS", 85), mention("Val135", "VAL", 135)],
            rejected_mentions=[rejected("Glu64")],
            pockets=pockets,
            change_type="pocket_split",
        )
    )

    result = run_refinement(refiner)

    assert [item.name for item in result.literature_pockets] == ["ATP pocket", "Allosteric pocket"]


def test_incorrectly_combined_pockets_split() -> None:
    pockets = [
        pocket("pocket-1a", "ATP pocket", [mention("Lys85", "LYS", 85)]),
        pocket("pocket-1b", "Allosteric pocket", [mention("Val135", "VAL", 135)]),
    ]
    refiner = stage(
        payload(
            accepted=[mention("Lys85", "LYS", 85), mention("Val135", "VAL", 135)],
            rejected_mentions=[rejected("Glu64")],
            pockets=pockets,
            change_type="pocket_split",
        )
    )

    result = run_refinement(refiner)

    assert len(result.literature_pockets) == 2
    assert refiner.change_log[0].change_type == "pocket_split"


@pytest.mark.parametrize(
    ("reason", "pocket_name"),
    [
        ("comparison_protein_pocket", "DAPK1 pocket"),
        ("ppi_only_site", "PPI interface"),
        ("dna_rna_binding_site", "RNA binding site"),
    ],
)
def test_pockets_rejected(reason: str, pocket_name: str) -> None:
    rejected_pocket = rejected(pocket_name, reason)
    refiner = stage(
        payload(
            accepted=[mention("Lys85", "LYS", 85)],
            rejected_mentions=[rejected("Glu64"), rejected_pocket],
            pockets=[pocket("pocket-1", "ATP pocket", [mention("Lys85", "LYS", 85)])],
            change_type="pocket_rejected",
        )
    )

    result = run_refinement(refiner)

    assert reason in {item.reason for item in result.rejected_mentions}


def test_evidence_preserved_for_every_accepted_residue_and_chain_null_when_unstated() -> None:
    lys = mention("Lys85", "LYS", 85, chain_id=None)
    refiner = stage(
        payload(
            accepted=[lys],
            rejected_mentions=[rejected("Glu64")],
            pockets=[pocket("pocket-1", "ATP pocket", [lys])],
        )
    )

    result = run_refinement(refiner)

    assert all(item.evidence.text for item in result.accepted_mentions)
    assert result.accepted_mentions[0].residue.chain_id is None


def test_no_residue_added_from_general_knowledge() -> None:
    refiner = stage(
        payload(
            accepted=[mention("Lys85", "LYS", 85)],
            rejected_mentions=[rejected("Glu64")],
            pockets=[pocket("pocket-1", "ATP pocket", [mention("Lys85", "LYS", 85)])],
        )
    )

    result = run_refinement(refiner)

    assert "Gly63" not in {item.source_notation for item in result.accepted_mentions}


def test_malformed_output_repaired_once() -> None:
    repaired = payload(
        accepted=[mention("Lys85", "LYS", 85)],
        rejected_mentions=[rejected("Glu64")],
        pockets=[pocket("pocket-1", "ATP pocket", [mention("Lys85", "LYS", 85)])],
    )
    refiner = stage("not json", repaired)

    result = run_refinement(refiner)

    assert result.accepted_mentions[0].source_notation == "Lys85"
    assert refiner.last_invalid_response == "not json"


def test_repair_failure_raises_typed_error() -> None:
    refiner = stage("not json", "still not json")

    with pytest.raises(MalformedLLMResponseError):
        run_refinement(refiner)


def test_no_full_article_leakage_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    secret_text = "FULL CLEANED ARTICLE TEXT Lys85 C-4' A:LYS85 DO NOT LOG"
    refiner = stage(
        payload(
            accepted=[mention("Lys85", "LYS", 85)],
            rejected_mentions=[rejected("Glu64")],
            pockets=[pocket("pocket-1", "ATP pocket", [mention("Lys85", "LYS", 85)])],
        )
    )

    with caplog.at_level(logging.DEBUG):
        refiner.refine(
            requested_target="GSK3B",
            article=article(secret_text),
            extraction=extraction(),
            accepted_mentions=[mention("Lys85", "LYS", 85)],
            rejected_mentions=[rejected("Glu64")],
            target_aliases=["GSK-3β"],
        )

    assert secret_text not in caplog.text
