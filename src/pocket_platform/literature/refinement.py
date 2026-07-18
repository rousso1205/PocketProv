"""Literature-only refinement of extracted binding pockets."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.llm.base import LLMClient, LLMRequest
from pocket_platform.llm.prompts.refinement import (
    build_refinement_prompt,
    build_refinement_repair_prompt,
)
from pocket_platform.schemas.literature import (
    ExtractedResidueMention,
    LiteratureExtractionResult,
    LiteratureRefinementResult,
    RejectedResidueMention,
    StructuredArticle,
)

ChangeType = Literal[
    "residue_added",
    "residue_removed",
    "duplicate_pocket_merged",
    "pocket_split",
    "pocket_rejected",
]


class RefinementChange(BaseModel):
    """Auditable literature-refinement change-log entry."""

    change_type: ChangeType
    description: str = Field(min_length=1)
    related_id: str | None = None


class RefinementPayload(BaseModel):
    """Provider response payload for refinement plus sidecar change log."""

    refinement: LiteratureRefinementResult
    change_log: list[RefinementChange] = Field(default_factory=list)


@dataclass
class LiteratureRefinementStage:
    """Refine extracted literature pockets without structural information."""

    llm_client: LLMClient
    settings: LLMSettings
    last_invalid_response: str | None = None
    change_log: list[RefinementChange] = field(default_factory=list)

    def refine(
        self,
        *,
        requested_target: str,
        article: StructuredArticle,
        extraction: LiteratureExtractionResult,
        accepted_mentions: list[ExtractedResidueMention],
        rejected_mentions: list[RejectedResidueMention],
        target_aliases: list[str] | None = None,
    ) -> LiteratureRefinementResult:
        """Return a schema-validated literature refinement result."""

        article_text = _structured_article_text(article, self.settings.maximum_article_characters)
        response = self.llm_client.generate(
            LLMRequest(
                prompt=build_refinement_prompt(
                    requested_target=requested_target,
                    article=article,
                    extraction=extraction,
                    accepted_count=len(accepted_mentions),
                    rejected_count=len(rejected_mentions),
                    article_text=article_text,
                ),
                json_response_mode=True,
                request_metadata={
                    "stage": "literature_pocket_refinement",
                    "paper_id": article.metadata.paper_id,
                    "target_name": requested_target,
                },
            )
        )
        try:
            payload = _parse_refinement_payload(
                response.raw_text,
                article,
                requested_target,
                target_aliases or [],
                rejected_mentions,
            )
        except MalformedLLMResponseError as error:
            self.last_invalid_response = response.raw_text
            repair_response = self.llm_client.generate(
                LLMRequest(
                    prompt=build_refinement_repair_prompt(
                        requested_target=requested_target,
                        article=article,
                        invalid_response=response.raw_text,
                        validation_error=str(error),
                    ),
                    json_response_mode=True,
                    request_metadata={
                        "stage": "literature_pocket_refinement_schema_repair",
                        "paper_id": article.metadata.paper_id,
                        "target_name": requested_target,
                    },
                )
            )
            payload = _parse_refinement_payload(
                repair_response.raw_text,
                article,
                requested_target,
                target_aliases or [],
                rejected_mentions,
            )

        self.change_log = payload.change_log
        return payload.refinement


def refine_literature_pockets(
    *,
    requested_target: str,
    article: StructuredArticle,
    extraction: LiteratureExtractionResult,
    accepted_mentions: list[ExtractedResidueMention],
    rejected_mentions: list[RejectedResidueMention],
    llm_client: LLMClient,
    settings: LLMSettings,
    target_aliases: list[str] | None = None,
) -> LiteratureRefinementResult:
    """Convenience function for literature-only pocket refinement."""

    return LiteratureRefinementStage(llm_client=llm_client, settings=settings).refine(
        requested_target=requested_target,
        article=article,
        extraction=extraction,
        accepted_mentions=accepted_mentions,
        rejected_mentions=rejected_mentions,
        target_aliases=target_aliases,
    )


def _parse_refinement_payload(
    raw_text: str,
    article: StructuredArticle,
    requested_target: str,
    target_aliases: list[str],
    previous_rejected_mentions: list[RejectedResidueMention],
) -> RefinementPayload:
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as error:
        msg = "literature refinement response is not valid JSON"
        raise MalformedLLMResponseError(msg) from error
    if not isinstance(parsed, dict):
        raise MalformedLLMResponseError("literature refinement response must be a JSON object")
    if sorted(parsed) != ["change_log", "refinement"]:
        msg = "refinement response must contain refinement and change_log"
        raise MalformedLLMResponseError(msg)
    try:
        payload = RefinementPayload.model_validate(parsed)
    except ValidationError as error:
        msg = "literature refinement response failed schema validation"
        raise MalformedLLMResponseError(msg) from error

    _validate_refinement_contract(
        payload.refinement,
        article,
        requested_target,
        target_aliases,
        previous_rejected_mentions,
    )
    return payload


def _validate_refinement_contract(
    refinement: LiteratureRefinementResult,
    article: StructuredArticle,
    requested_target: str,
    target_aliases: list[str],
    previous_rejected_mentions: list[RejectedResidueMention],
) -> None:
    if refinement.article_id != article.metadata.paper_id:
        raise MalformedLLMResponseError("refinement article_id does not match article")
    if refinement.requested_target != requested_target:
        raise MalformedLLMResponseError("refinement requested_target does not match input")
    if refinement.target_aliases != target_aliases:
        raise MalformedLLMResponseError("refinement target_aliases do not match input")

    missing_rejected = {
        mention.mention_id
        for mention in previous_rejected_mentions
        if mention.mention_id not in {item.mention_id for item in refinement.rejected_mentions}
    }
    if missing_rejected:
        raise MalformedLLMResponseError(
            f"refinement dropped previously rejected mentions: {sorted(missing_rejected)}"
        )

    for mention in refinement.accepted_mentions:
        if not mention.evidence.text:
            raise MalformedLLMResponseError(
                f"accepted mention {mention.mention_id} is missing evidence"
            )


def _structured_article_text(article: StructuredArticle, maximum_characters: int) -> str:
    chunks: list[str] = []
    if article.metadata.title:
        chunks.append(f"Title\n{article.metadata.title}")
    for section in article.sections:
        chunks.append(f"[{section.section_id}] {section.title}\n{section.text}")
    text = "\n\n".join(chunks)
    return text[:maximum_characters]
