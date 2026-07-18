import json
import logging

import pytest

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.literature.relevance import PaperRelevanceClassifier
from pocket_platform.llm.base import LLMRequest
from pocket_platform.llm.fake_client import FakeLLMClient
from pocket_platform.schemas.literature import PaperMetadata, StructuredArticle, StructuredSection


def article(*, title: str = "GSK3B inhibitor study", text: str) -> StructuredArticle:
    return StructuredArticle(
        metadata=PaperMetadata(paper_id="paper-1", title=title),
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
) -> str:
    evidence = []
    if evidence_text is not None:
        evidence.append(
            {
                "text": evidence_text,
                "source_id": "section-1",
                "section_title": "Results",
                "start_char": None,
                "end_char": None,
            }
        )
    return json.dumps(
        {
            "paper_id": "paper-1",
            "is_relevant": is_relevant,
            "target_matches": target_matches,
            "contains_residue_level_binding_evidence": contains_residue_level_binding_evidence,
            "confidence": 0.9 if is_relevant else 0.2,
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


def test_malformed_json_after_repair_failure_raises() -> None:
    relevance_classifier = classifier("not json", "still not json")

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
    assert client.requests[0].request_metadata["stage"] == "paper_relevance"
