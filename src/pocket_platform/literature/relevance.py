"""Paper relevance classification using a provider-independent LLM client."""

from __future__ import annotations

import json
from dataclasses import dataclass

from pydantic import ValidationError

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.llm.base import LLMClient, LLMRequest
from pocket_platform.llm.prompts.relevance import (
    build_relevance_prompt,
    build_relevance_repair_prompt,
)
from pocket_platform.schemas.literature import PaperRelevance, StructuredArticle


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
            )
            repair_response = self.llm_client.generate(
                LLMRequest(
                    prompt=repair_prompt,
                    json_response_mode=True,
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
        msg = "paper relevance response failed schema validation"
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


def _structured_article_text(article: StructuredArticle, maximum_characters: int) -> str:
    chunks: list[str] = []
    if article.metadata.title:
        chunks.append(f"Title\n{article.metadata.title}")
    for section in article.sections:
        chunks.append(f"[{section.section_id}] {section.title}\n{section.text}")
    text = "\n\n".join(chunks)
    return text[:maximum_characters]
