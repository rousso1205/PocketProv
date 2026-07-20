"""Paper relevance classification using a provider-independent LLM client."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.llm.base import LLMClient, LLMRequest
from pocket_platform.llm.prompts.relevance import (
    article_evidence_snippets,
    build_relevance_prompt,
    build_relevance_repair_prompt,
)
from pocket_platform.schemas.literature import PaperRelevance, StructuredArticle

RESIDUE_NOTATION_PATTERN = re.compile(
    r"\b(?:Ala|Arg|Asn|Asp|Cys|Gln|Glu|Gly|His|Ile|Leu|Lys|Met|Phe|Pro|Ser|Thr|Trp|Tyr|Val)"
    r"\s*\d+[A-Za-z]?\b",
    re.IGNORECASE,
)


@dataclass
class PaperRelevanceClassifier:
    """Classify whether a cleaned article supports target pocket analysis.

    This stage validates paper-level relevance only. It does not extract pocket
    residues, attribute individual residues to targets, call GROBID, or inspect
    protein structures.
    """

    llm_client: LLMClient
    settings: LLMSettings
    last_invalid_response: str | None = None

    def classify(
        self,
        *,
        requested_target: str,
        article: StructuredArticle,
        gene_symbol: str | None = None,
        uniprot_id: str | None = None,
    ) -> PaperRelevance:
        """Return a schema-validated paper relevance decision."""

        article_text = _structured_article_text(article, self.settings.maximum_article_characters)
        response_schema = paper_relevance_response_schema(article)
        prompt = build_relevance_prompt(
            requested_target=requested_target,
            gene_symbol=gene_symbol,
            uniprot_id=uniprot_id,
            article=article,
            article_text=article_text,
        )
        response = self.llm_client.generate(
            LLMRequest(
                prompt=prompt,
                json_response_mode=True,
                response_json_schema=response_schema,
                request_metadata={
                    "stage": "paper_relevance",
                    "paper_id": article.metadata.paper_id,
                    "target_name": requested_target,
                },
            )
        )
        try:
            return _parse_relevance_response(response.raw_text, article)
        except MalformedLLMResponseError as error:
            self.last_invalid_response = response.raw_text
            repair_prompt = build_relevance_repair_prompt(
                requested_target=requested_target,
                article=article,
                invalid_response=response.raw_text,
                validation_error=str(error),
                response_schema=response_schema,
            )
            repair_response = self.llm_client.generate(
                LLMRequest(
                    prompt=repair_prompt,
                    json_response_mode=True,
                    response_json_schema=response_schema,
                    request_metadata={
                        "stage": "paper_relevance_schema_repair",
                        "paper_id": article.metadata.paper_id,
                        "target_name": requested_target,
                    },
                )
            )
            return _parse_relevance_response(repair_response.raw_text, article)


def classify_paper_relevance(
    *,
    requested_target: str,
    article: StructuredArticle,
    llm_client: LLMClient,
    settings: LLMSettings,
    gene_symbol: str | None = None,
    uniprot_id: str | None = None,
) -> PaperRelevance:
    """Convenience function for one paper-level relevance classification."""

    return PaperRelevanceClassifier(llm_client=llm_client, settings=settings).classify(
        requested_target=requested_target,
        article=article,
        gene_symbol=gene_symbol,
        uniprot_id=uniprot_id,
    )


def paper_relevance_response_schema(article: StructuredArticle) -> dict[str, Any]:
    """Return an article-specific PaperRelevance JSON schema for structured LLM output."""

    schema = deepcopy(PaperRelevance.model_json_schema())
    paper_id_schema = schema["properties"]["paper_id"]
    paper_id_schema["const"] = article.metadata.paper_id
    source_id_schema = schema["$defs"]["EvidenceSpan"]["properties"]["source_id"]
    source_id_schema["enum"] = [section.section_id for section in article.sections]
    evidence_snippets = _schema_evidence_snippets(article)
    evidence_texts = [text for _, _, text in evidence_snippets]
    if evidence_texts:
        text_schema = schema["$defs"]["EvidenceSpan"]["properties"]["text"]
        text_schema["enum"] = evidence_texts
        schema["properties"]["evidence"]["items"] = _section_bound_evidence_item_schema(
            schema=schema,
            evidence_snippets=evidence_snippets,
        )
    return schema


def _section_bound_evidence_item_schema(
    *,
    schema: dict[str, Any],
    evidence_snippets: list[tuple[str, str, str]],
) -> dict[str, Any]:
    evidence_span_schema = schema["$defs"]["EvidenceSpan"]
    variants: list[dict[str, Any]] = []
    for source_id, title, text in evidence_snippets:
        variant = deepcopy(evidence_span_schema)
        properties = variant["properties"]
        properties["text"] = {"const": text, "title": "Text", "type": "string"}
        properties["source_id"] = {
            "const": source_id,
            "title": "Source Id",
            "type": "string",
        }
        properties["section_title"] = {
            "anyOf": [{"const": title}, {"type": "null"}],
            "default": None,
            "title": "Section Title",
        }
        variants.append(variant)
    return {"anyOf": variants}


def _schema_evidence_snippets(article: StructuredArticle) -> list[tuple[str, str, str]]:
    snippets = article_evidence_snippets(article)
    residue_snippets = [
        snippet for snippet in snippets if RESIDUE_NOTATION_PATTERN.search(snippet[2])
    ]
    return residue_snippets or snippets


def _parse_relevance_response(raw_text: str, article: StructuredArticle) -> PaperRelevance:
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as error:
        raise MalformedLLMResponseError("paper relevance response is not valid JSON") from error
    if not isinstance(parsed, dict):
        raise MalformedLLMResponseError("paper relevance response must be a JSON object")
    allowed_fields = set(PaperRelevance.model_fields)
    extra_fields = sorted(set(parsed) - allowed_fields)
    if extra_fields:
        msg = f"paper relevance response has unexpected fields: {extra_fields}"
        raise MalformedLLMResponseError(msg)
    try:
        relevance = PaperRelevance.model_validate(parsed)
    except ValidationError as error:
        msg = f"paper relevance response failed schema validation: {error}"
        raise MalformedLLMResponseError(msg) from error

    _validate_relevance_contract(relevance, article)
    return relevance


def _validate_relevance_contract(
    relevance: PaperRelevance,
    article: StructuredArticle,
) -> None:
    if relevance.paper_id != article.metadata.paper_id:
        raise MalformedLLMResponseError("paper relevance response paper_id does not match article")
    if relevance.is_relevant and not relevance.evidence:
        raise MalformedLLMResponseError("positive relevance decisions require evidence")
    if relevance.contains_residue_level_binding_evidence and not relevance.evidence:
        raise MalformedLLMResponseError("residue-level binding evidence requires evidence spans")
    if relevance.contains_residue_level_binding_evidence and not _has_residue_notation(
        relevance
    ):
        raise MalformedLLMResponseError(
            "residue-level binding evidence requires residue notation in evidence or reason"
        )
    section_ids = {section.section_id for section in article.sections}
    sections_by_id = {section.section_id: section for section in article.sections}
    invalid_source_ids = [
        evidence.source_id
        for evidence in relevance.evidence
        if evidence.source_id not in section_ids
    ]
    if invalid_source_ids:
        msg = f"relevance evidence source_id does not match article sections: {invalid_source_ids}"
        raise MalformedLLMResponseError(msg)
    misplaced_evidence = [
        evidence.source_id
        for evidence in relevance.evidence
        if evidence.source_id in sections_by_id
        and evidence.text not in sections_by_id[evidence.source_id].text
    ]
    if misplaced_evidence:
        msg = (
            "relevance evidence text must occur exactly in the referenced article "
            f"section: {misplaced_evidence}"
        )
        raise MalformedLLMResponseError(msg)


def _has_residue_notation(relevance: PaperRelevance) -> bool:
    evidence_text = " ".join(item.text for item in relevance.evidence)
    reason = relevance.reason or ""
    return bool(RESIDUE_NOTATION_PATTERN.search(f"{evidence_text} {reason}"))


def _structured_article_text(article: StructuredArticle, maximum_characters: int) -> str:
    chunks: list[str] = []
    if article.metadata.title:
        chunks.append(f"Title\n{article.metadata.title}")
    for section in article.sections:
        chunks.append(f"[{section.section_id}] {section.title}\n{section.text}")
    text = "\n\n".join(chunks)
    return text[:maximum_characters]
