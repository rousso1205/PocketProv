"""Initial literature pocket and residue extraction from cleaned articles."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.literature.residue_candidates import (
    ResidueCandidate,
    candidate_to_mention,
    discover_residue_candidates,
)
from pocket_platform.llm.base import LLMClient, LLMRequest
from pocket_platform.llm.prompts.extraction import (
    build_extraction_prompt,
    build_extraction_repair_prompt,
)
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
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
EMPTY_RESIDUE_EXTRACTION_MESSAGE = (
    "residue-level relevant article requires at least one extracted residue mention"
)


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

        residue_candidates = discover_residue_candidates(article)
        article_text = _structured_article_text(article, self.settings.maximum_article_characters)
        response_schema = literature_extraction_response_schema(
            article,
            relevance,
        )
        response = self.llm_client.generate(
            LLMRequest(
                prompt=build_extraction_prompt(
                    requested_target=requested_target,
                    article=article,
                    relevance=relevance,
                    article_text=article_text,
                ),
                json_response_mode=True,
                response_json_schema=response_schema,
                request_metadata={
                    "stage": "literature_pocket_extraction",
                    "paper_id": article.metadata.paper_id,
                    "target_name": requested_target,
                },
            )
        )
        try:
            return _parse_extraction_response(
                response.raw_text,
                article,
                relevance,
                residue_candidates,
            )
        except MalformedLLMResponseError as error:
            self.last_invalid_response = response.raw_text
            repair_response = self.llm_client.generate(
                LLMRequest(
                    prompt=build_extraction_repair_prompt(
                        requested_target=requested_target,
                        article=article,
                        invalid_response=response.raw_text,
                        validation_error=str(error),
                        response_schema=response_schema,
                    ),
                    json_response_mode=True,
                    response_json_schema=response_schema,
                    request_metadata={
                        "stage": "literature_pocket_extraction_schema_repair",
                        "paper_id": article.metadata.paper_id,
                        "target_name": requested_target,
                    },
                )
            )
            try:
                return _parse_extraction_response(
                    repair_response.raw_text,
                    article,
                    relevance,
                    residue_candidates,
                )
            except MalformedLLMResponseError as repair_error:
                if _is_empty_residue_extraction_error(repair_error):
                    return _fallback_explicit_residue_extraction(
                        requested_target=requested_target,
                        article=article,
                        relevance=relevance,
                        original_error=repair_error,
                    )
                raise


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


def literature_extraction_response_schema(
    article: StructuredArticle,
    relevance: PaperRelevance,
) -> dict[str, Any]:
    """Return an article-specific LiteratureExtractionResult schema."""

    schema = deepcopy(LiteratureExtractionResult.model_json_schema())
    _forbid_extra_properties(schema)
    schema["properties"]["article_id"]["const"] = article.metadata.paper_id
    schema["properties"]["relevance"] = {
        "const": relevance.model_dump(mode="json"),
        "title": "Relevance",
    }
    if relevance.contains_residue_level_binding_evidence:
        schema["properties"]["pockets"]["minItems"] = 1
        pocket_schema = schema["$defs"]["ExtractedLiteraturePocket"]["properties"]
        pocket_schema["residue_mentions"]["minItems"] = 1
    return schema


def _parse_extraction_response(
    raw_text: str,
    article: StructuredArticle,
    relevance: PaperRelevance,
    residue_candidates: list[ResidueCandidate] | None = None,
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
        msg = f"literature extraction response failed schema validation: {error}"
        raise MalformedLLMResponseError(msg) from error

    _validate_extraction_contract(extraction, article, relevance, residue_candidates or [])
    return _reconstruct_candidate_backed_mentions(extraction, residue_candidates or [])


def _validate_extraction_contract(
    extraction: LiteratureExtractionResult,
    article: StructuredArticle,
    relevance: PaperRelevance,
    residue_candidates: list[ResidueCandidate],
) -> None:
    if extraction.article_id != article.metadata.paper_id:
        raise MalformedLLMResponseError("extraction article_id does not match article")
    if extraction.relevance != relevance:
        raise MalformedLLMResponseError("extraction relevance must match validated relevance")
    mention_count = sum(len(pocket.residue_mentions) for pocket in extraction.pockets)
    if relevance.contains_residue_level_binding_evidence and mention_count == 0:
        raise MalformedLLMResponseError(EMPTY_RESIDUE_EXTRACTION_MESSAGE)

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
            if mention.mention_id.startswith("candidate-"):
                _validate_candidate_reference(mention.mention_id, residue_candidates)


def _validate_candidate_reference(
    mention_id: str,
    residue_candidates: list[ResidueCandidate],
) -> None:
    candidate_by_id = {candidate.candidate_id: candidate for candidate in residue_candidates}
    candidate = candidate_by_id.get(mention_id)
    if candidate is None:
        raise MalformedLLMResponseError(f"extraction referenced unknown candidate ID {mention_id}")
    if candidate.candidate_type != "protein_residue_candidate":
        raise MalformedLLMResponseError(
            f"extraction accepted non-protein candidate ID {mention_id}"
        )


def _reconstruct_candidate_backed_mentions(
    extraction: LiteratureExtractionResult,
    residue_candidates: list[ResidueCandidate],
) -> LiteratureExtractionResult:
    candidate_by_id = {candidate.candidate_id: candidate for candidate in residue_candidates}
    pockets: list[ExtractedLiteraturePocket] = []
    for pocket in extraction.pockets:
        mentions = [
            (
                candidate_to_mention(
                    candidate_by_id[mention.mention_id],
                    pocket_name=mention.pocket_name or pocket.name,
                    attributed_target=mention.attributed_target,
                    confidence=mention.confidence,
                )
                if mention.mention_id in candidate_by_id
                else mention
            )
            for mention in pocket.residue_mentions
        ]
        pockets.append(pocket.model_copy(update={"residue_mentions": mentions}))
    return extraction.model_copy(update={"pockets": pockets})


def _reject_extra_fields(parsed: dict[str, object], allowed_fields: set[str], label: str) -> None:
    extra_fields = sorted(set(parsed) - allowed_fields)
    if extra_fields:
        raise MalformedLLMResponseError(f"{label} response has unexpected fields: {extra_fields}")


def _forbid_extra_properties(schema_part: Any) -> None:
    if isinstance(schema_part, dict):
        if schema_part.get("type") == "object" and "properties" in schema_part:
            schema_part["additionalProperties"] = False
        for value in schema_part.values():
            _forbid_extra_properties(value)
    elif isinstance(schema_part, list):
        for item in schema_part:
            _forbid_extra_properties(item)


def _is_empty_residue_extraction_error(error: MalformedLLMResponseError) -> bool:
    return EMPTY_RESIDUE_EXTRACTION_MESSAGE in str(error)


def _fallback_explicit_residue_extraction(
    *,
    requested_target: str,
    article: StructuredArticle,
    relevance: PaperRelevance,
    original_error: MalformedLLMResponseError,
) -> LiteratureExtractionResult:
    mentions = [
        candidate_to_mention(candidate)
        for candidate in discover_residue_candidates(article)
        if candidate.candidate_type == "protein_residue_candidate"
    ]
    if not mentions:
        msg = "residue-level relevant article has no deterministic protein residue candidates"
        raise MalformedLLMResponseError(msg) from original_error
    pocket = ExtractedLiteraturePocket(
        pocket_id="fallback-literature-pocket-1",
        name="literature-supported binding site",
        description=(
            "Deterministic fallback from exact residue-bearing article evidence "
            f"after empty LLM extraction for {requested_target}."
        ),
        evidence=[mentions[0].evidence],
        residue_mentions=mentions,
    )
    extraction = LiteratureExtractionResult(
        article_id=article.metadata.paper_id,
        relevance=relevance,
        pockets=[pocket],
        rejected_mentions=[],
    )
    _validate_extraction_contract(
        extraction,
        article,
        relevance,
        discover_residue_candidates(article),
    )
    return extraction


def _structured_article_text(article: StructuredArticle, maximum_characters: int) -> str:
    chunks: list[str] = []
    if article.metadata.title:
        chunks.append(f"Title\n{article.metadata.title}")
    for section in article.sections:
        chunks.append(f"[{section.section_id}] {section.title}\n{section.text}")
    text = "\n\n".join(chunks)
    return text[:maximum_characters]
