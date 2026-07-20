import json
import logging

import pytest

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.literature.extraction import (
    LiteraturePocketExtractor,
    literature_extraction_response_schema,
)
from pocket_platform.llm.base import LLMRequest
from pocket_platform.llm.fake_client import FakeLLMClient
from pocket_platform.schemas.common import EvidenceSpan
from pocket_platform.schemas.literature import (
    PaperMetadata,
    PaperRelevance,
    StructuredArticle,
    StructuredSection,
)


def article(text: str) -> StructuredArticle:
    return StructuredArticle(
        metadata=PaperMetadata(paper_id="paper-1", title="Pocket article"),
        sections=[
            StructuredSection(
                section_id="section-1",
                title="Results",
                text=text,
                section_type="body",
            )
        ],
        source_artifact_id="grobid:tei:1",
    )


def relevance(*, is_relevant: bool = True) -> PaperRelevance:
    evidence = [
        EvidenceSpan(
            text="GSK3B inhibitor binding involves Lys85.",
            source_id="section-1",
            section_title="Results",
        )
    ]
    return PaperRelevance(
        paper_id="paper-1",
        is_relevant=is_relevant,
        target_matches=is_relevant,
        contains_residue_level_binding_evidence=is_relevant,
        confidence=0.9 if is_relevant else 0.1,
        evidence=evidence if is_relevant else [],
        reason="relevant" if is_relevant else "not relevant",
    )


def extraction_json(
    *,
    pockets: list[dict[str, object]],
    rejected_mentions: list[dict[str, object]] | None = None,
) -> str:
    return json.dumps(
        {
            "article_id": "paper-1",
            "relevance": relevance().model_dump(mode="json"),
            "pockets": pockets,
            "rejected_mentions": rejected_mentions or [],
        }
    )


def pocket(
    *,
    pocket_id: str = "pocket-1",
    name: str = "ATP binding pocket",
    description: str = "type: ATP site; ligands: inhibitor A",
    residues: list[dict[str, object]],
) -> dict[str, object]:
    return {
        "pocket_id": pocket_id,
        "name": name,
        "description": description,
        "evidence": [evidence("GSK3B inhibitor binding involves Lys85.")],
        "residue_mentions": residues,
        "information_type": "literature_supported",
    }


def residue(
    notation: str,
    name: str,
    number: int,
    *,
    chain_id: str | None = None,
    attributed_target: str = "GSK3B",
) -> dict[str, object]:
    return {
        "mention_id": f"mention-{notation}",
        "residue": {
            "residue_name": name,
            "residue_number": number,
            "chain_id": chain_id,
            "insertion_code": None,
            "is_standard_amino_acid": True,
            "non_standard_label": None,
        },
        "source_notation": notation,
        "attributed_target": attributed_target,
        "confidence": 0.86,
        "evidence": evidence(f"{notation} supports inhibitor binding."),
        "pocket_name": "ATP binding pocket",
    }


def rejected(notation: str, reason: str) -> dict[str, object]:
    return {
        "mention_id": f"rejected-{notation}",
        "source_notation": notation,
        "normalized_residue": None,
        "evidence": evidence(f"{notation} was mentioned but is not a protein residue."),
        "reason": reason,
        "attributed_target": None,
    }


def evidence(text: str) -> dict[str, object]:
    return {
        "text": text,
        "source_id": "section-1",
        "section_title": "Results",
        "start_char": None,
        "end_char": None,
    }


def extractor(*responses: str) -> LiteraturePocketExtractor:
    return LiteraturePocketExtractor(
        llm_client=FakeLLMClient(responses),
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    )


def test_extraction_requests_article_specific_json_schema() -> None:
    class CapturingClient:
        model_name = "capture"
        endpoint = "capture://local"

        def __init__(self) -> None:
            self.requests: list[LLMRequest] = []

        def generate(self, request: LLMRequest):
            self.requests.append(request)
            return FakeLLMClient(
                [
                    extraction_json(
                        pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])]
                    )
                ]
            ).generate(request)

    article_obj = article("GSK3B inhibitor binding involves Lys85.")
    relevance_obj = relevance()
    client = CapturingClient()

    LiteraturePocketExtractor(
        llm_client=client,
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    ).extract(
        requested_target="GSK3B",
        article=article_obj,
        relevance=relevance_obj,
    )

    expected_schema = literature_extraction_response_schema(article_obj, relevance_obj)
    assert client.requests[0].response_json_schema == expected_schema
    assert expected_schema["additionalProperties"] is False
    assert expected_schema["properties"]["article_id"]["const"] == "paper-1"
    assert expected_schema["properties"]["relevance"]["const"] == relevance_obj.model_dump(
        mode="json"
    )
    assert expected_schema["properties"]["pockets"]["minItems"] == 1
    assert (
        expected_schema["$defs"]["ExtractedLiteraturePocket"]["properties"][
            "residue_mentions"
        ]["minItems"]
        == 1
    )


def test_non_relevant_extraction_schema_allows_empty_pockets() -> None:
    schema = literature_extraction_response_schema(
        article("Unrelated article."),
        relevance(is_relevant=False),
    )

    assert "minItems" not in schema["properties"]["pockets"]


def test_one_pocket_with_valid_residues() -> None:
    result = extractor(
        extraction_json(pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])])
    ).extract(
        requested_target="GSK3B",
        article=article("GSK3B inhibitor binding involves Lys85."),
        relevance=relevance(),
    )

    assert len(result.pockets) == 1
    assert result.pockets[0].name == "ATP binding pocket"
    assert result.pockets[0].residue_mentions[0].source_notation == "Lys85"
    assert "ligands: inhibitor A" in (result.pockets[0].description or "")


def test_multiple_distinct_pockets_are_not_merged() -> None:
    result = extractor(
        extraction_json(
            pockets=[
                pocket(
                    pocket_id="pocket-1",
                    name="ATP pocket",
                    residues=[residue("Lys85", "LYS", 85)],
                ),
                pocket(
                    pocket_id="pocket-2",
                    name="Allosteric pocket",
                    residues=[residue("Val135", "VAL", 135)],
                ),
            ]
        )
    ).extract(
        requested_target="GSK3B",
        article=article("Two separate pockets are described."),
        relevance=relevance(),
    )

    assert [item.name for item in result.pockets] == ["ATP pocket", "Allosteric pocket"]


def test_no_pocket_after_relevance_false() -> None:
    fake = FakeLLMClient(["should not be consumed"])
    result = LiteraturePocketExtractor(
        llm_client=fake,
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    ).extract(
        requested_target="GSK3B",
        article=article("Unrelated article."),
        relevance=relevance(is_relevant=False),
    )

    assert result.pockets == []
    assert result.rejected_mentions == []


def test_empty_repaired_extraction_falls_back_to_explicit_article_residues() -> None:
    empty = extraction_json(pockets=[], rejected_mentions=[])
    pocket_extractor = extractor(empty, empty)

    result = pocket_extractor.extract(
        requested_target="GSK3B",
        article=article("GSK3B inhibitor binding involves Lys85."),
        relevance=relevance(),
    )

    assert pocket_extractor.last_invalid_response == empty
    assert result.pockets[0].pocket_id == "fallback-literature-pocket-1"
    assert result.pockets[0].residue_mentions[0].source_notation == "Lys85"
    assert result.pockets[0].residue_mentions[0].attributed_target == "unknown"
    assert result.pockets[0].residue_mentions[0].mention_id == "candidate-0001"


def test_candidate_backed_extraction_reconstructs_trusted_evidence_and_section() -> None:
    tampered = residue("Lys85", "LYS", 85)
    tampered["mention_id"] = "candidate-0001"
    tampered["source_notation"] = "Invented999"
    tampered["evidence"] = evidence("invented evidence")

    result = extractor(extraction_json(pockets=[pocket(residues=[tampered])])).extract(
        requested_target="GSK3B",
        article=article("GSK3B inhibitor binding involves Lys85."),
        relevance=relevance(),
    )

    mention = result.pockets[0].residue_mentions[0]
    assert mention.mention_id == "candidate-0001"
    assert mention.source_notation == "Lys85"
    assert mention.evidence.text == "GSK3B inhibitor binding involves Lys85."
    assert mention.evidence.source_id == "section-1"


def test_extraction_rejects_invented_candidate_id() -> None:
    invented = residue("Lys85", "LYS", 85)
    invented["mention_id"] = "candidate-9999"

    with pytest.raises(MalformedLLMResponseError, match="unknown candidate ID"):
        extractor(
            extraction_json(pockets=[pocket(residues=[invented])]),
            extraction_json(pockets=[pocket(residues=[invented])]),
        ).extract(
            requested_target="GSK3B",
            article=article("GSK3B inhibitor binding involves Lys85."),
            relevance=relevance(),
        )


def test_empty_repaired_extraction_without_article_residues_still_fails() -> None:
    empty = extraction_json(pockets=[], rejected_mentions=[])
    pocket_extractor = extractor(empty, empty)

    with pytest.raises(MalformedLLMResponseError, match="no deterministic protein residue"):
        pocket_extractor.extract(
            requested_target="GSK3B",
            article=article("GSK3B inhibitor binding is described without residue notation."),
            relevance=relevance(),
        )


def test_empty_repaired_extraction_fallback_preserves_comparison_sentence_residues() -> None:
    empty = extraction_json(pockets=[], rejected_mentions=[])
    text = (
        "The C-4' of morin bound GSK3b binds to the carboxyl group of Asn64, "
        "whereas those that bound DAPK1 bound to the ε2 oxygen of Glu64 and "
        "the amino group of Phe162."
    )

    result = extractor(empty, empty).extract(
        requested_target="GSK3B",
        article=article(text),
        relevance=relevance(),
    )

    mentions = result.pockets[0].residue_mentions
    assert [item.source_notation for item in mentions] == ["Asn64", "Glu64", "Phe162"]
    assert {item.evidence.text for item in mentions} == {text}


def test_comparison_protein_residue_mentions_preserved() -> None:
    result = extractor(
        extraction_json(
            pockets=[
                pocket(
                    residues=[residue("Glu64", "GLU", 64, attributed_target="DAPK1")]
                )
            ]
        )
    ).extract(
        requested_target="GSK3B",
        article=article("DAPK1 Glu64 is compared with the GSK3B pocket."),
        relevance=relevance(),
    )

    mention = result.pockets[0].residue_mentions[0]
    assert mention.source_notation == "Glu64"
    assert mention.attributed_target == "DAPK1"


def test_his6_p21_and_ligand_atom_notation_are_rejected_or_ignored() -> None:
    result = extractor(
        extraction_json(
            pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])],
            rejected_mentions=[
                rejected("His6", "expression_tag_artifact"),
                rejected("P21", "crystallographic_notation"),
            ],
        )
    ).extract(
        requested_target="GSK3B",
        article=article("His6, P21, C-3 and C-4' appear near Lys85."),
        relevance=relevance(),
    )

    retained = [item.source_notation for item in result.pockets[0].residue_mentions]
    rejected_notations = [item.source_notation for item in result.rejected_mentions]
    assert retained == ["Lys85"]
    assert rejected_notations == ["His6", "P21"]
    assert "C-3" not in retained
    assert "C-4'" not in retained


def test_valid_lys85_asp133_val135_retained() -> None:
    result = extractor(
        extraction_json(
            pockets=[
                pocket(
                    residues=[
                        residue("Lys85", "LYS", 85),
                        residue("Asp133", "ASP", 133),
                        residue("Val135", "VAL", 135),
                    ]
                )
            ]
        )
    ).extract(
        requested_target="GSK3B",
        article=article("Lys85, Asp133 and Val135 contact the inhibitor."),
        relevance=relevance(),
    )

    assert [item.source_notation for item in result.pockets[0].residue_mentions] == [
        "Lys85",
        "Asp133",
        "Val135",
    ]


def test_chain_explicitly_stated_and_absent_chain_remains_null() -> None:
    result = extractor(
        extraction_json(
            pockets=[
                pocket(
                    residues=[
                        residue("A:LYS85", "LYS", 85, chain_id="A"),
                        residue("Asp133", "ASP", 133),
                    ]
                )
            ]
        )
    ).extract(
        requested_target="GSK3B",
        article=article("A:LYS85 and Asp133 contact inhibitor."),
        relevance=relevance(),
    )

    first, second = result.pockets[0].residue_mentions
    assert first.residue.chain_id == "A"
    assert second.residue.chain_id is None


def test_malformed_json_with_successful_repair() -> None:
    repaired = extraction_json(pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])])
    pocket_extractor = extractor("not json", repaired)

    result = pocket_extractor.extract(
        requested_target="GSK3B",
        article=article("Lys85 contacts inhibitor."),
        relevance=relevance(),
    )

    assert result.pockets[0].residue_mentions[0].source_notation == "Lys85"
    assert pocket_extractor.last_invalid_response == "not json"


def test_article_summary_shaped_extraction_repairs_to_locked_result() -> None:
    invalid = json.dumps(
        {
            "paper_id": "paper-1",
            "title": "Pocket article",
            "abstract": "summary",
            "sections": [],
            "figures": [],
        }
    )
    repaired = extraction_json(pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])])
    pocket_extractor = extractor(invalid, repaired)

    result = pocket_extractor.extract(
        requested_target="GSK3B",
        article=article("GSK3B inhibitor binding involves Lys85."),
        relevance=relevance(),
    )

    assert pocket_extractor.last_invalid_response == invalid
    assert result.article_id == "paper-1"
    assert result.pockets[0].residue_mentions[0].source_notation == "Lys85"


def test_empty_extraction_repair_prompt_includes_residue_evidence_hints() -> None:
    class CapturingClient:
        model_name = "capture"
        endpoint = "capture://local"

        def __init__(self) -> None:
            self.requests: list[LLMRequest] = []
            self.responses = [
                extraction_json(pockets=[], rejected_mentions=[]),
                extraction_json(
                    pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])]
                ),
            ]

        def generate(self, request: LLMRequest):
            self.requests.append(request)
            return FakeLLMClient([self.responses.pop(0)]).generate(request)

    article_obj = article(
        "The hydroxyl group at C-3 forms an ionic interaction with Lys85."
    )
    client = CapturingClient()

    LiteraturePocketExtractor(
        llm_client=client,
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    ).extract(
        requested_target="GSK3B",
        article=article_obj,
        relevance=relevance(),
    )

    assert len(client.requests) == 2
    assert "Validated relevance evidence spans:" in client.requests[0].prompt
    assert "- Lys85" in client.requests[0].prompt
    assert "Article evidence hints:" in client.requests[1].prompt
    assert "ionic interaction with Lys85" in client.requests[1].prompt
    assert "Do not return empty pockets" in client.requests[1].prompt


def test_extraction_repair_request_includes_schema_and_forbidden_summary_keys() -> None:
    class CapturingClient:
        model_name = "capture"
        endpoint = "capture://local"

        def __init__(self) -> None:
            self.requests: list[LLMRequest] = []
            self.responses = [
                json.dumps({"title": "Pocket article", "sections": []}),
                extraction_json(pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])]),
            ]

        def generate(self, request: LLMRequest):
            self.requests.append(request)
            return FakeLLMClient([self.responses.pop(0)]).generate(request)

    article_obj = article("GSK3B inhibitor binding involves Lys85.")
    relevance_obj = relevance()
    client = CapturingClient()

    LiteraturePocketExtractor(
        llm_client=client,
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    ).extract(
        requested_target="GSK3B",
        article=article_obj,
        relevance=relevance_obj,
    )

    assert len(client.requests) == 2
    assert client.requests[1].response_json_schema == literature_extraction_response_schema(
        article_obj,
        relevance_obj,
    )
    assert "Required LiteratureExtractionResult JSON schema:" in client.requests[1].prompt
    assert "Remove top-level fields such as title" in client.requests[1].prompt
    assert "article_id must exactly equal: paper-1" in client.requests[1].prompt
    assert "relevance must exactly equal the validated PaperRelevance object" in (
        client.requests[1].prompt
    )


def test_malformed_json_after_repair_failure() -> None:
    pocket_extractor = extractor("not json", "still not json")

    with pytest.raises(MalformedLLMResponseError):
        pocket_extractor.extract(
            requested_target="GSK3B",
            article=article("Lys85 contacts inhibitor."),
            relevance=relevance(),
        )


def test_malformed_amino_acid_name_rejected_by_validation() -> None:
    bad = residue("Foo85", "FOO", 85)
    pocket_extractor = extractor(
        extraction_json(pockets=[pocket(residues=[bad])]),
        extraction_json(pockets=[pocket(residues=[bad])]),
    )

    with pytest.raises(MalformedLLMResponseError):
        pocket_extractor.extract(
            requested_target="GSK3B",
            article=article("Foo85 is malformed."),
            relevance=relevance(),
        )


def test_no_full_article_leakage_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    secret_text = "FULL CLEANED ARTICLE TEXT Lys85 C-4' A:LYS85 DO NOT LOG"
    pocket_extractor = extractor(
        extraction_json(pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])])
    )

    with caplog.at_level(logging.DEBUG):
        pocket_extractor.extract(
            requested_target="GSK3B",
            article=article(secret_text),
            relevance=relevance(),
        )

    assert secret_text not in caplog.text
