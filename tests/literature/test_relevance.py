import json
import logging

import pytest

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.literature.relevance import (
    PaperRelevanceClassifier,
    paper_relevance_response_schema,
)
from pocket_platform.llm.base import LLMRequest
from pocket_platform.llm.fake_client import FakeLLMClient
from pocket_platform.schemas.literature import (
    PaperMetadata,
    StructuredArticle,
    StructuredSection,
)

REAL_FAILURE_EVIDENCE = (
    "The hydroxyl group at C-3 in the C ring makes a polar interaction with "
    "the side chain of Lys85."
)


def article(
    *,
    title: str = "GSK3B inhibitor study",
    text: str,
    paper_id: str = "paper-1",
) -> StructuredArticle:
    return StructuredArticle(
        metadata=PaperMetadata(paper_id=paper_id, title=title),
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


def multi_section_article() -> StructuredArticle:
    return StructuredArticle(
        metadata=PaperMetadata(paper_id="paper-1", title="GSK3B inhibitor study"),
        sections=[
            StructuredSection(
                section_id="abstract-0001",
                title="Abstract",
                text="The abstract mentions GSK3B inhibitor binding at Lys85.",
                section_type="abstract",
            ),
            StructuredSection(
                section_id="section-0007",
                title="Results",
                text=(
                    "The structure revealed that morin inhibits GSK3b by binding "
                    "to the ATP binding pocket near Lys85."
                ),
                section_type="body",
            ),
            StructuredSection(
                section_id="figure_caption-0013",
                title="Figure 1",
                text="Figure caption shows morin near Lys85.",
                section_type="figure_caption",
            ),
        ],
        source_artifact_id="grobid:tei:1",
    )


def classifier(*responses: str) -> PaperRelevanceClassifier:
    return PaperRelevanceClassifier(
        llm_client=FakeLLMClient(responses),
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    )


def relevance_json(
    *,
    is_relevant: bool,
    target_matches: bool,
    contains_residue_level_binding_evidence: bool,
    evidence_text: str | None,
    reason: str,
    confidence: float | int | None = None,
    source_id: str = "section-1",
    section_title: str = "Results",
    paper_id: str = "paper-1",
) -> str:
    evidence = []
    if evidence_text is not None:
        evidence.append(
            {
                "text": evidence_text,
                "source_id": source_id,
                "section_title": section_title,
                "start_char": None,
                "end_char": None,
            }
        )
    return json.dumps(
        {
            "paper_id": paper_id,
            "is_relevant": is_relevant,
            "target_matches": target_matches,
            "contains_residue_level_binding_evidence": contains_residue_level_binding_evidence,
            "confidence": confidence if confidence is not None else 0.9 if is_relevant else 0.2,
            "evidence": evidence,
            "reason": reason,
        }
    )


def test_clearly_relevant_article() -> None:
    text = "GSK3B inhibitor binding involves Lys85 and Asp133 in the ATP pocket."
    result = classifier(
        relevance_json(
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            evidence_text=text,
            reason="Target small-molecule site with residue evidence.",
        )
    ).classify(requested_target="GSK3B", article=article(text=text))

    assert result.is_relevant is True
    assert result.target_matches is True
    assert result.evidence[0].text == text


def test_wrong_protein_is_irrelevant() -> None:
    text = "DAPK1 inhibitor binding involves Glu64."
    result = classifier(
        relevance_json(
            is_relevant=False,
            target_matches=False,
            contains_residue_level_binding_evidence=False,
            evidence_text=None,
            reason="Article concerns DAPK1, not the requested target.",
        )
    ).classify(requested_target="GSK3B", article=article(title="DAPK1 study", text=text))

    assert result.is_relevant is False
    assert result.target_matches is False


def test_target_mentioned_but_no_pocket_is_irrelevant() -> None:
    text = "GSK3B expression was measured in cells."
    result = classifier(
        relevance_json(
            is_relevant=False,
            target_matches=True,
            contains_residue_level_binding_evidence=False,
            evidence_text=None,
            reason="Target mentioned without binding-pocket description.",
        )
    ).classify(requested_target="GSK3B", article=article(text=text))

    assert result.is_relevant is False


def test_small_molecule_site_with_residue_evidence_is_relevant() -> None:
    text = "The ATP-competitive inhibitor contacts Lys85 in GSK3B."
    result = classifier(
        relevance_json(
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            evidence_text="The ATP-competitive inhibitor contacts Lys85 in GSK3B.",
            reason="Small-molecule binding with residue evidence.",
        )
    ).classify(requested_target="GSK3B", article=article(text=text))

    assert result.contains_residue_level_binding_evidence is True


def test_residue_level_positive_requires_residue_notation_in_evidence_or_reason() -> None:
    text = "The morin binding environment."
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="The paper describes binding but names no residue.",
    )
    relevance_classifier = classifier(invalid, invalid)

    with pytest.raises(MalformedLLMResponseError, match="requires residue notation"):
        relevance_classifier.classify(requested_target="GSK3B", article=article(text=text))


@pytest.mark.parametrize("confidence", [0.0, 0.95, 1.0])
def test_normalized_confidence_values_are_accepted(confidence: float) -> None:
    text = "GSK3B inhibitor binding involves Lys85."
    result = classifier(
        relevance_json(
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            evidence_text=text,
            reason="Relevant.",
            confidence=confidence,
        )
    ).classify(requested_target="GSK3B", article=article(text=text))

    assert result.confidence == confidence


@pytest.mark.parametrize("confidence", [95, 1.01, -0.01])
def test_out_of_range_confidence_fails_validation(confidence: float | int) -> None:
    text = "GSK3B inhibitor binding involves Lys85."
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="Invalid confidence.",
        confidence=confidence,
    )
    relevance_classifier = classifier(invalid, invalid)

    with pytest.raises(MalformedLLMResponseError):
        relevance_classifier.classify(requested_target="GSK3B", article=article(text=text))


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("GSK3B binds a scaffold protein through a PPI interface at the N terminus.", "PPI-only."),
        ("GSK3B associates with RNA-binding proteins in a complex.", "RNA-binding context."),
        (
            "Docking predicted an inhibitor pose for GSK3B but gave no residue evidence.",
            "Docking only.",
        ),
    ],
)
def test_excluded_contexts_are_irrelevant(text: str, reason: str) -> None:
    result = classifier(
        relevance_json(
            is_relevant=False,
            target_matches=True,
            contains_residue_level_binding_evidence=False,
            evidence_text=None,
            reason=reason,
        )
    ).classify(requested_target="GSK3B", article=article(text=text))

    assert result.is_relevant is False


def test_malformed_json_followed_by_successful_schema_repair() -> None:
    good = relevance_json(
        is_relevant=False,
        target_matches=True,
        contains_residue_level_binding_evidence=False,
        evidence_text=None,
        reason="Repaired valid response.",
    )
    relevance_classifier = classifier("not json", good)

    result = relevance_classifier.classify(
        requested_target="GSK3B",
        article=article(text="GSK3B is mentioned without pocket evidence."),
    )

    assert result.reason == "Repaired valid response."
    assert relevance_classifier.last_invalid_response == "not json"


def test_relevance_requests_paper_relevance_json_schema() -> None:
    class CapturingClient:
        model_name = "capture"
        endpoint = "capture://local"

        def __init__(self) -> None:
            self.requests: list[LLMRequest] = []

        def generate(self, request: LLMRequest):
            self.requests.append(request)
            return FakeLLMClient(
                [
                    relevance_json(
                        is_relevant=True,
                        target_matches=True,
                        contains_residue_level_binding_evidence=True,
                        evidence_text="GSK3B inhibitor contacts Lys85.",
                        reason="Relevant.",
                    )
                ]
            ).generate(request)

    client = CapturingClient()
    relevance_classifier = PaperRelevanceClassifier(
        llm_client=client,
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    )

    relevance_classifier.classify(
        requested_target="GSK3B",
        article=article(text="GSK3B inhibitor contacts Lys85."),
    )

    expected_schema = paper_relevance_response_schema(
        article(text="GSK3B inhibitor contacts Lys85.")
    )
    assert client.requests[0].response_json_schema == expected_schema


def test_runtime_schema_contains_exact_article_source_id_enum() -> None:
    schema = paper_relevance_response_schema(multi_section_article())

    assert schema["$defs"]["EvidenceSpan"]["properties"]["source_id"]["enum"] == [
        "abstract-0001",
        "section-0007",
        "figure_caption-0013",
    ]


def test_runtime_schema_constrains_paper_id_to_article_id() -> None:
    article_obj = article(
        text="GSK3B inhibitor binding involves Lys85.",
        paper_id="gsk3b-stage1-structured-article",
    )
    schema = paper_relevance_response_schema(article_obj)

    assert schema["properties"]["paper_id"]["const"] == "gsk3b-stage1-structured-article"


def test_runtime_schema_constrains_evidence_text_to_exact_article_spans() -> None:
    wrapped_text = (
        "To measure the binding affinity of morin to GSK3b, we performed SPR experiments.\n"
        "The kinetic results showed that the binding affinity was about 67 mM."
    )
    schema = paper_relevance_response_schema(article(text=wrapped_text))

    text_enum = schema["$defs"]["EvidenceSpan"]["properties"]["text"]["enum"]
    assert text_enum == [
        "To measure the binding affinity of morin to GSK3b, we performed SPR experiments.",
        "The kinetic results showed that the binding affinity was about 67 mM.",
    ]


def test_runtime_schema_prefers_residue_bearing_exact_spans_when_available() -> None:
    text = (
        "The morin binding environment.\n"
        "The hydroxyl group at the C-3 in the C ring makes a polar interaction with Lys85."
    )
    schema = paper_relevance_response_schema(article(text=text))

    text_enum = schema["$defs"]["EvidenceSpan"]["properties"]["text"]["enum"]
    assert text_enum == [
        "The hydroxyl group at the C-3 in the C ring makes a polar interaction with Lys85."
    ]


def test_runtime_schema_binds_evidence_text_to_source_section() -> None:
    article_obj = StructuredArticle(
        metadata=PaperMetadata(paper_id="paper-1", title="GSK3B inhibitor study"),
        sections=[
            StructuredSection(
                section_id="section-0009",
                title="Binding affinity",
                text="To measure binding, morin was passed over GSK3b.",
                section_type="body",
            ),
            StructuredSection(
                section_id="section-0011",
                title="Accession number",
                text="The coordinates of GSK3b with morin have been deposited.",
                section_type="body",
            ),
        ],
        source_artifact_id="grobid:tei:1",
    )
    schema = paper_relevance_response_schema(article_obj)

    variants = schema["properties"]["evidence"]["items"]["anyOf"]
    source_text_pairs = {
        (
            variant["properties"]["source_id"]["const"],
            variant["properties"]["text"]["const"],
        )
        for variant in variants
    }

    assert source_text_pairs == {
        ("section-0009", "To measure binding, morin was passed over GSK3b."),
        ("section-0011", "The coordinates of GSK3b with morin have been deposited."),
    }


def test_runtime_schema_generation_is_deterministic() -> None:
    article_obj = multi_section_article()

    assert paper_relevance_response_schema(article_obj) == paper_relevance_response_schema(
        article_obj
    )


def test_runtime_schema_deep_copy_does_not_leak_source_ids_between_articles() -> None:
    first = paper_relevance_response_schema(multi_section_article())
    second_article = article(text="GSK3B inhibitor contacts Lys85.")
    second = paper_relevance_response_schema(second_article)

    first["$defs"]["EvidenceSpan"]["properties"]["source_id"]["enum"].append("leaked-id")

    assert paper_relevance_response_schema(second_article) == second
    assert second["$defs"]["EvidenceSpan"]["properties"]["source_id"]["enum"] == ["section-1"]


def test_valid_runtime_source_id_is_accepted() -> None:
    text = (
        "The structure revealed that morin inhibits GSK3b by binding "
        "to the ATP binding pocket near Lys85."
    )
    result = classifier(
        relevance_json(
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            evidence_text=text,
            reason="Relevant.",
            source_id="section-0007",
            section_title="Results",
        )
    ).classify(requested_target="GSK3B", article=multi_section_article())

    assert result.evidence[0].source_id == "section-0007"


@pytest.mark.parametrize("source_id", ["structuredarticle:section1", "section1"])
def test_invented_source_ids_are_rejected(source_id: str) -> None:
    text = (
        "The structure revealed that morin inhibits GSK3b by binding "
        "to the ATP binding pocket near Lys85."
    )
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="Relevant.",
        source_id=source_id,
    )
    relevance_classifier = classifier(invalid, invalid)

    with pytest.raises(MalformedLLMResponseError):
        relevance_classifier.classify(requested_target="GSK3B", article=multi_section_article())


def test_repair_changes_invented_source_id_to_exact_valid_article_id() -> None:
    text = (
        "The structure revealed that morin inhibits GSK3b by binding "
        "to the ATP binding pocket near Lys85."
    )
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="The paper reports GSK3B binding-pocket evidence near Lys85.",
        confidence=100,
        source_id="structuredarticle:section1",
    )
    repaired = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="The paper reports GSK3B binding-pocket evidence near Lys85.",
        confidence=1.0,
        source_id="section-0007",
        section_title="Results",
    )
    relevance_classifier = classifier(invalid, repaired)

    result = relevance_classifier.classify(
        requested_target="GSK3B",
        article=multi_section_article(),
    )

    assert relevance_classifier.last_invalid_response == invalid
    assert result.confidence == 1.0
    assert result.evidence[0].source_id == "section-0007"
    assert result.evidence[0].text == text


def test_repair_changes_paraphrased_evidence_to_exact_article_span() -> None:
    exact_text = (
        "The structure revealed that morin inhibits GSK3b by binding "
        "to the ATP binding pocket near Lys85."
    )
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text="Morin binds the GSK3B ATP pocket.",
        reason="The paper reports GSK3B binding-pocket evidence near Lys85.",
        confidence=100,
        source_id="structuredarticle:section1",
    )
    repaired = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=exact_text,
        reason="The paper reports GSK3B binding-pocket evidence near Lys85.",
        confidence=1.0,
        source_id="section-0007",
        section_title="Results",
    )
    relevance_classifier = classifier(invalid, repaired)

    result = relevance_classifier.classify(
        requested_target="GSK3B",
        article=multi_section_article(),
    )

    assert relevance_classifier.last_invalid_response == invalid
    assert result.evidence[0].text == exact_text
    assert result.evidence[0].source_id == "section-0007"


def test_repair_changes_placeholder_paper_id_to_exact_article_id() -> None:
    text = "GSK3B inhibitor binding involves Lys85."
    article_obj = article(
        text=text,
        paper_id="gsk3b-stage1-structured-article",
    )
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="Relevant residue-level evidence near Lys85.",
        confidence=100,
        paper_id="paper-1",
    )
    repaired = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="Relevant residue-level evidence near Lys85.",
        confidence=1.0,
        paper_id="gsk3b-stage1-structured-article",
    )
    relevance_classifier = classifier(invalid, repaired)

    result = relevance_classifier.classify(
        requested_target="GSK3B",
        article=article_obj,
    )

    assert relevance_classifier.last_invalid_response == invalid
    assert result.paper_id == "gsk3b-stage1-structured-article"
    assert result.confidence == 1.0


def test_repair_changes_wrapped_section_paraphrase_to_copyable_exact_span() -> None:
    exact_text = (
        "The hydroxyl group at the C-3 in the C ring makes a polar interaction with Lys85."
    )
    article_obj = article(
        text=(
            "The hydroxyl group at the C-3 in the C ring makes a polar interaction with Lys85.\n"
            "The kinetic results showed that the binding affinity was about 67 mM."
        ),
        paper_id="gsk3b-stage1-structured-article",
    )
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text="SPR experiments measured morin binding affinity to GSK3B.",
        reason="Relevant residue-level evidence near Lys85.",
        confidence=95,
        paper_id="paper-1",
    )
    repaired = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=exact_text,
        reason="Relevant residue-level evidence near Lys85.",
        confidence=0.95,
        paper_id="gsk3b-stage1-structured-article",
    )
    relevance_classifier = classifier(invalid, repaired)

    result = relevance_classifier.classify(
        requested_target="GSK3B",
        article=article_obj,
    )

    assert relevance_classifier.last_invalid_response == invalid
    assert result.paper_id == "gsk3b-stage1-structured-article"
    assert result.evidence[0].text == exact_text


def test_evidence_text_must_occur_in_referenced_section() -> None:
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text="This sentence is not in the article section.",
        reason="Relevant.",
        source_id="section-0007",
        section_title="Results",
    )
    relevance_classifier = classifier(invalid, invalid)

    with pytest.raises(MalformedLLMResponseError):
        relevance_classifier.classify(requested_target="GSK3B", article=multi_section_article())


def test_evidence_assigned_to_wrong_valid_section_is_rejected() -> None:
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text="Figure caption shows morin near Lys85.",
        reason="Relevant.",
        source_id="section-0007",
        section_title="Results",
    )
    relevance_classifier = classifier(invalid, invalid)

    with pytest.raises(MalformedLLMResponseError):
        relevance_classifier.classify(requested_target="GSK3B", article=multi_section_article())


@pytest.mark.parametrize(
    ("source_id", "section_title", "text"),
    [
        (
            "abstract-0001",
            "Abstract",
            "The abstract mentions GSK3B inhibitor binding at Lys85.",
        ),
        ("figure_caption-0013", "Figure 1", "Figure caption shows morin near Lys85."),
    ],
)
def test_abstract_and_figure_caption_source_ids_are_supported(
    source_id: str,
    section_title: str,
    text: str,
) -> None:
    result = classifier(
        relevance_json(
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            evidence_text=text,
            reason="Relevant.",
            source_id=source_id,
            section_title=section_title,
        )
    ).classify(requested_target="GSK3B", article=multi_section_article())

    assert result.evidence[0].source_id == source_id


def test_plain_evidence_strings_fail_initial_validation_and_repair_to_evidence_spans() -> None:
    invalid = json.dumps(
        {
            "paper_id": "paper-1",
            "is_relevant": True,
            "target_matches": True,
            "contains_residue_level_binding_evidence": True,
            "confidence": 0.9,
            "evidence": [REAL_FAILURE_EVIDENCE],
            "reason": "Relevant.",
        }
    )
    repaired = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=REAL_FAILURE_EVIDENCE,
        reason="Relevant.",
    )
    relevance_classifier = classifier(invalid, repaired)

    result = relevance_classifier.classify(
        requested_target="GSK3B",
        article=article(text=REAL_FAILURE_EVIDENCE),
    )

    assert relevance_classifier.last_invalid_response == invalid
    assert result.evidence[0].text == REAL_FAILURE_EVIDENCE
    assert result.evidence[0].source_id == "section-1"


def test_percentage_confidence_fails_initial_validation_and_repairs_to_decimal() -> None:
    text = "GSK3B inhibitor binding involves Lys85."
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="Relevant.",
        confidence=95,
    )
    repaired = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="Relevant.",
        confidence=0.95,
    )
    relevance_classifier = classifier(invalid, repaired)

    result = relevance_classifier.classify(requested_target="GSK3B", article=article(text=text))

    assert relevance_classifier.last_invalid_response == invalid
    assert result.confidence == 0.95
    assert result.evidence[0].text == text
    assert result.evidence[0].source_id == "section-1"


def test_confidence_repair_failure_still_raises_malformed_response() -> None:
    text = "GSK3B inhibitor binding involves Lys85."
    invalid = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=text,
        reason="Still invalid.",
        confidence=95,
    )
    relevance_classifier = classifier(invalid, invalid)

    with pytest.raises(MalformedLLMResponseError):
        relevance_classifier.classify(requested_target="GSK3B", article=article(text=text))


def test_invalid_evidence_after_repair_raises_malformed_response() -> None:
    invalid = json.dumps(
        {
            "paper_id": "paper-1",
            "is_relevant": True,
            "target_matches": True,
            "contains_residue_level_binding_evidence": True,
            "confidence": 0.9,
            "evidence": [REAL_FAILURE_EVIDENCE],
            "reason": "Relevant.",
        }
    )
    relevance_classifier = classifier(invalid, invalid)

    with pytest.raises(MalformedLLMResponseError):
        relevance_classifier.classify(
            requested_target="GSK3B",
            article=article(text=REAL_FAILURE_EVIDENCE),
        )


def test_repair_request_includes_schema_and_validation_error() -> None:
    class CapturingClient:
        model_name = "capture"
        endpoint = "capture://local"

        def __init__(self) -> None:
            self.requests: list[LLMRequest] = []
            self.responses = [
                json.dumps(
                    {
                        "paper_id": "paper-1",
                        "is_relevant": True,
                        "target_matches": True,
                        "contains_residue_level_binding_evidence": True,
                        "confidence": 0.9,
                        "evidence": [REAL_FAILURE_EVIDENCE],
                        "reason": "Relevant.",
                    }
                ),
                relevance_json(
                    is_relevant=True,
                    target_matches=True,
                    contains_residue_level_binding_evidence=True,
                    evidence_text=REAL_FAILURE_EVIDENCE,
                    reason="Relevant.",
                ),
            ]

        def generate(self, request: LLMRequest):
            self.requests.append(request)
            return FakeLLMClient([self.responses.pop(0)]).generate(request)

    client = CapturingClient()
    relevance_classifier = PaperRelevanceClassifier(
        llm_client=client,
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    )

    relevance_classifier.classify(
        requested_target="GSK3B",
        article=article(text=REAL_FAILURE_EVIDENCE),
    )

    assert len(client.requests) == 2
    assert client.requests[1].response_json_schema == paper_relevance_response_schema(
        article(text=REAL_FAILURE_EVIDENCE)
    )
    assert "Validation errors:" in client.requests[1].prompt
    assert "Required PaperRelevance JSON schema:" in client.requests[1].prompt
    assert "Complete allowed source-ID list:" in client.requests[1].prompt
    assert "Article section text for evidence repair:" in client.requests[1].prompt
    assert "Copyable exact evidence spans by section:" in client.requests[1].prompt
    assert REAL_FAILURE_EVIDENCE in client.requests[1].prompt
    assert "paper_id must exactly equal: paper-1" in client.requests[1].prompt
    assert "- section-1: Results" in client.requests[1].prompt
    assert "0.0 <= confidence <= 1.0" in client.requests[1].prompt
    assert "convert it to a\nnormalized decimal" in client.requests[1].prompt
    assert (
        "Do not change evidence or the scientific relevance decision"
        in client.requests[1].prompt
    )
    assert "convert each string into an\nEvidenceSpan object" in client.requests[1].prompt
    assert "Copyable exact evidence\nspans list" in client.requests[1].prompt
    assert "exact contiguous substring from the referenced Article section text" in (
        client.requests[1].prompt
    )
    assert "Application code will not substitute source IDs or evidence text" in (
        client.requests[1].prompt
    )


def test_malformed_json_after_repair_failure_raises() -> None:
    relevance_classifier = classifier("not json", "still not json")

    with pytest.raises(MalformedLLMResponseError):
        relevance_classifier.classify(
            requested_target="GSK3B",
            article=article(text="GSK3B inhibitor contacts Lys85."),
        )


def test_evidence_source_ids_must_refer_to_article_sections() -> None:
    invalid_source_id = json.dumps(
        {
            "paper_id": "paper-1",
            "is_relevant": True,
            "target_matches": True,
            "contains_residue_level_binding_evidence": True,
            "confidence": 0.9,
            "evidence": [
                {
                    "text": "GSK3B inhibitor contacts Lys85.",
                    "source_id": "missing-section",
                    "section_title": "Results",
                    "start_char": None,
                    "end_char": None,
                }
            ],
            "reason": "Relevant.",
        }
    )
    relevance_classifier = classifier(invalid_source_id, invalid_source_id)

    with pytest.raises(MalformedLLMResponseError):
        relevance_classifier.classify(
            requested_target="GSK3B",
            article=article(text="GSK3B inhibitor contacts Lys85."),
        )


def test_evidence_required_for_positive_decisions() -> None:
    positive_without_evidence = relevance_json(
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        evidence_text=None,
        reason="Invalid positive response.",
    )
    relevance_classifier = classifier(positive_without_evidence, positive_without_evidence)

    with pytest.raises(MalformedLLMResponseError):
        relevance_classifier.classify(
            requested_target="GSK3B",
            article=article(text="GSK3B inhibitor contacts Lys85."),
        )


def test_fake_client_deterministic_behavior_for_relevance() -> None:
    first = relevance_json(
        is_relevant=False,
        target_matches=False,
        contains_residue_level_binding_evidence=False,
        evidence_text=None,
        reason="First response.",
    )
    second = relevance_json(
        is_relevant=False,
        target_matches=True,
        contains_residue_level_binding_evidence=False,
        evidence_text=None,
        reason="Second response.",
    )
    relevance_classifier = classifier(first, second)

    first_result = relevance_classifier.classify(
        requested_target="GSK3B",
        article=article(text="DAPK1 study."),
    )
    second_result = relevance_classifier.classify(
        requested_target="GSK3B",
        article=article(text="GSK3B expression."),
    )

    assert first_result.reason == "First response."
    assert second_result.reason == "Second response."


def test_no_full_article_leakage_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    secret_text = "FULL CLEANED ARTICLE TEXT Lys85 C-4' A:LYS85 DO NOT LOG"
    relevance_classifier = classifier(
        relevance_json(
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            evidence_text=secret_text,
            reason="Relevant.",
        )
    )

    with caplog.at_level(logging.DEBUG):
        relevance_classifier.classify(requested_target="GSK3B", article=article(text=secret_text))

    assert secret_text not in caplog.text


def test_prompt_uses_cleaned_structured_article_text() -> None:
    class CapturingClient:
        model_name = "capture"
        endpoint = "capture://local"

        def __init__(self) -> None:
            self.requests: list[LLMRequest] = []

        def generate(self, request: LLMRequest):
            self.requests.append(request)
            return FakeLLMClient(
                [
                    relevance_json(
                        is_relevant=False,
                        target_matches=True,
                        contains_residue_level_binding_evidence=False,
                        evidence_text=None,
                        reason="No pocket.",
                    )
                ]
            ).generate(request)

    client = CapturingClient()
    relevance_classifier = PaperRelevanceClassifier(
        llm_client=client,
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    )

    relevance_classifier.classify(
        requested_target="GSK3B",
        article=article(text="Cleaned section text, not raw PDF bytes."),
        gene_symbol="GSK3B",
        uniprot_id="P49841",
    )

    assert "Cleaned section text, not raw PDF bytes." in client.requests[0].prompt
    assert "confidence is a normalized decimal" in client.requests[0].prompt
    assert "Valid examples: 0.0, 0.5, 0.95, 1.0." in client.requests[0].prompt
    assert "Invalid examples: 50, 95, 100." in client.requests[0].prompt
    assert "Never use percentage values." in client.requests[0].prompt
    assert "exact contiguous substring copied from the cleaned\n  article" in (
        client.requests[0].prompt
    )
    assert "Prefer evidence.text values from this copyable exact-span list" in (
        client.requests[0].prompt
    )
    assert client.requests[0].request_metadata["stage"] == "paper_relevance"
