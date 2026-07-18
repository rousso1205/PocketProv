"""Initial literature pocket and residue extraction from cleaned articles."""

from __future__ import annotations

import json
from dataclasses import dataclass

from pydantic import ValidationError

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.llm.base import LLMClient, LLMRequest
from pocket_platform.llm.prompts.extraction import (
    build_extraction_prompt,
    build_extraction_repair_prompt,
)
from pocket_platform.schemas.literature import (
    LiteratureExtractionResult,
    PaperRelevance,
    StructuredArticle,
)

STANDARD_AMINO_ACIDS = {
    "ALA",
    "ARG",
    "ASN",
    "ASP",
    "CYS",
    "GLN",
    "GLU",
    "GLY",
    "HIS",
    "ILE",
    "LEU",
    "LYS",
    "MET",
    "PHE",
    "PRO",
    "SER",
    "THR",
    "TRP",
    "TYR",
    "VAL",
}


@dataclass
class LiteraturePocketExtractor:
    """Extract explicit literature pockets without refinement or structure use."""

    llm_client: LLMClient
    settings: LLMSettings
    last_invalid_response: str | None = None

    def extract(
        self,
        *,
        requested_target: str,
        article: StructuredArticle,
        relevance: PaperRelevance,
    ) -> LiteratureExtractionResult:
        """Return a schema-validated raw literature extraction result."""

        if not relevance.is_relevant:
            return LiteratureExtractionResult(
                article_id=article.metadata.paper_id,
                relevance=relevance,
                pockets=[],
                rejected_mentions=[],
            )

        article_text = _structured_article_text(article, self.settings.maximum_article_characters)
        response = self.llm_client.generate(
            LLMRequest(
                prompt=build_extraction_prompt(
                    requested_target=requested_target,
                    article=article,
                    relevance=relevance,
                    article_text=article_text,
                ),
                json_response_mode=True,
                request_metadata={
                    "stage": "literature_pocket_extraction",
                    "paper_id": article.metadata.paper_id,
                    "target_name": requested_target,
                },
            )
        )
        try:
            return _parse_extraction_response(response.raw_text, article, relevance)
        except MalformedLLMResponseError as error:
            self.last_invalid_response = response.raw_text
            repair_response = self.llm_client.generate(
                LLMRequest(
                    prompt=build_extraction_repair_prompt(
                        requested_target=requested_target,
                        article=article,
                        invalid_response=response.raw_text,
                        validation_error=str(error),
                    ),
                    json_response_mode=True,
                    request_metadata={
                        "stage": "literature_pocket_extraction_schema_repair",
                        "paper_id": article.metadata.paper_id,
                        "target_name": requested_target,
                    },
                )
            )
            return _parse_extraction_response(repair_response.raw_text, article, relevance)


def extract_literature_pockets(
    *,
    requested_target: str,
    article: StructuredArticle,
    relevance: PaperRelevance,
    llm_client: LLMClient,
    settings: LLMSettings,
) -> LiteratureExtractionResult:
    """Convenience function for one raw literature extraction."""

    return LiteraturePocketExtractor(llm_client=llm_client, settings=settings).extract(
        requested_target=requested_target,
        article=article,
        relevance=relevance,
    )


def _parse_extraction_response(
    raw_text: str,
    article: StructuredArticle,
    relevance: PaperRelevance,
) -> LiteratureExtractionResult:
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as error:
        msg = "literature extraction response is not valid JSON"
        raise MalformedLLMResponseError(msg) from error
    if not isinstance(parsed, dict):
        raise MalformedLLMResponseError("literature extraction response must be a JSON object")
    _reject_extra_fields(parsed, set(LiteratureExtractionResult.model_fields), "extraction")

    try:
        extraction = LiteratureExtractionResult.model_validate(parsed)
    except ValidationError as error:
        msg = "literature extraction response failed schema validation"
        raise MalformedLLMResponseError(msg) from error

    _validate_extraction_contract(extraction, article, relevance)
    return extraction


def _validate_extraction_contract(
    extraction: LiteratureExtractionResult,
    article: StructuredArticle,
    relevance: PaperRelevance,
) -> None:
    if extraction.article_id != article.metadata.paper_id:
        raise MalformedLLMResponseError("extraction article_id does not match article")
    if extraction.relevance != relevance:
        raise MalformedLLMResponseError("extraction relevance must match validated relevance")

    for pocket in extraction.pockets:
        if not pocket.evidence:
            raise MalformedLLMResponseError(f"pocket {pocket.pocket_id} is missing evidence")
        for mention in pocket.residue_mentions:
            residue = mention.residue
            residue_name = residue.residue_name.upper()
            if residue_name not in STANDARD_AMINO_ACIDS and residue.is_standard_amino_acid:
                msg = (
                    f"mention {mention.mention_id} has malformed amino-acid name "
                    f"{residue.residue_name}"
                )
                raise MalformedLLMResponseError(msg)
            if not residue.is_standard_amino_acid and not residue.non_standard_label:
                msg = f"mention {mention.mention_id} marks non-standard residue without label"
                raise MalformedLLMResponseError(msg)


def _reject_extra_fields(parsed: dict[str, object], allowed_fields: set[str], label: str) -> None:
    extra_fields = sorted(set(parsed) - allowed_fields)
    if extra_fields:
        raise MalformedLLMResponseError(f"{label} response has unexpected fields: {extra_fields}")


def _structured_article_text(article: StructuredArticle, maximum_characters: int) -> str:
    chunks: list[str] = []
    if article.metadata.title:
        chunks.append(f"Title\n{article.metadata.title}")
    for section in article.sections:
        chunks.append(f"[{section.section_id}] {section.title}\n{section.text}")
    text = "\n\n".join(chunks)
    return text[:maximum_characters]
