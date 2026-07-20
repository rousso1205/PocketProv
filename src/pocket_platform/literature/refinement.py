"""Literature-only refinement of extracted binding pockets."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.llm.base import LLMClient, LLMRequest
from pocket_platform.llm.prompts.refinement import (
    build_refinement_prompt,
    build_refinement_repair_prompt,
)
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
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


class RefinementDraft(BaseModel):
    """Provider-owned refinement fields.

    Rejected mentions are intentionally absent. They are immutable
    application-owned audit records and are copied into the final public
    LiteratureRefinementResult after provider output validation.
    """

    article_id: str
    requested_target: str
    target_aliases: list[str] = Field(default_factory=list)
    accepted_mentions: list[ExtractedResidueMention] = Field(default_factory=list)
    literature_pockets: list[ExtractedLiteraturePocket] = Field(default_factory=list)

    model_config = {"extra": "forbid"}


class RefinementProviderPayload(BaseModel):
    """Provider response payload for accepted refinement plus sidecar change log."""

    refinement: RefinementDraft
    change_log: list[RefinementChange] = Field(default_factory=list)

    model_config = {"extra": "forbid"}


class RefinementPayload(BaseModel):
    """Application-owned refinement payload returned by this module."""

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
        response_schema = refinement_payload_response_schema(
            article=article,
            requested_target=requested_target,
            target_aliases=target_aliases or [],
        )
        response = self.llm_client.generate(
            LLMRequest(
                prompt=build_refinement_prompt(
                    requested_target=requested_target,
                    article=article,
                    extraction=extraction,
                    accepted_count=len(accepted_mentions),
                    rejected_count=len(rejected_mentions),
                    article_text=article_text,
                    response_schema=response_schema,
                ),
                json_response_mode=True,
                response_json_schema=response_schema,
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
                accepted_mentions,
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
                        response_schema=response_schema,
                    ),
                    json_response_mode=True,
                    response_json_schema=response_schema,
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
                accepted_mentions,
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


def refinement_payload_response_schema(
    *,
    article: StructuredArticle,
    requested_target: str,
    target_aliases: list[str],
) -> dict[str, Any]:
    """Return an article-specific provider schema for structured output.

    The provider schema excludes rejected_mentions. The application restores
    previously validated rejected audit records verbatim after parsing.
    """

    schema = deepcopy(RefinementProviderPayload.model_json_schema())
    _forbid_extra_properties(schema)
    refinement_properties = schema["$defs"]["RefinementDraft"]["properties"]
    refinement_properties["article_id"]["const"] = article.metadata.paper_id
    refinement_properties["requested_target"]["const"] = requested_target
    refinement_properties["target_aliases"] = {
        "const": target_aliases,
        "title": "Target Aliases",
    }
    return schema


def _parse_refinement_payload(
    raw_text: str,
    article: StructuredArticle,
    requested_target: str,
    target_aliases: list[str],
    previous_accepted_mentions: list[ExtractedResidueMention],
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
        provider_payload = RefinementProviderPayload.model_validate(parsed)
    except ValidationError as error:
        msg = f"literature refinement response failed schema validation: {error}"
        raise MalformedLLMResponseError(msg) from error

    _validate_refinement_contract(
        provider_payload.refinement,
        article,
        requested_target,
        target_aliases,
        previous_accepted_mentions,
        previous_rejected_mentions,
    )
    accepted_by_id = {mention.mention_id: mention for mention in previous_accepted_mentions}
    accepted_ids = {
        mention.mention_id
        for mention in provider_payload.refinement.accepted_mentions
        if mention.mention_id in accepted_by_id
    }
    reconstructed_accepted = [
        accepted_by_id[mention_id]
        for mention_id in sorted(accepted_ids, key=_candidate_sort_key)
    ]
    reconstructed_pockets = _reconstruct_literature_pockets(
        provider_payload.refinement.literature_pockets,
        accepted_by_id,
        accepted_ids,
    )
    refinement = LiteratureRefinementResult(
        article_id=provider_payload.refinement.article_id,
        requested_target=provider_payload.refinement.requested_target,
        target_aliases=provider_payload.refinement.target_aliases,
        accepted_mentions=reconstructed_accepted,
        rejected_mentions=list(previous_rejected_mentions),
        literature_pockets=reconstructed_pockets,
    )
    return RefinementPayload(
        refinement=refinement,
        change_log=provider_payload.change_log,
    )


def _validate_refinement_contract(
    refinement: RefinementDraft,
    article: StructuredArticle,
    requested_target: str,
    target_aliases: list[str],
    previous_accepted_mentions: list[ExtractedResidueMention],
    previous_rejected_mentions: list[RejectedResidueMention],
) -> None:
    if refinement.article_id != article.metadata.paper_id:
        raise MalformedLLMResponseError("refinement article_id does not match article")
    if refinement.requested_target != requested_target:
        raise MalformedLLMResponseError("refinement requested_target does not match input")
    if refinement.target_aliases != target_aliases:
        raise MalformedLLMResponseError("refinement target_aliases do not match input")

    rejected_ids = {mention.mention_id for mention in previous_rejected_mentions}
    accepted_ids = {mention.mention_id for mention in previous_accepted_mentions}

    for accepted_mention in refinement.accepted_mentions:
        if accepted_mention.mention_id in rejected_ids:
            raise MalformedLLMResponseError(
                "refinement accepted mention references previously rejected candidate "
                f"{accepted_mention.mention_id}"
            )
        if accepted_mention.mention_id not in accepted_ids:
            continue
        trusted = next(
            item
            for item in previous_accepted_mentions
            if item.mention_id == accepted_mention.mention_id
        )
        if accepted_mention.source_notation != trusted.source_notation:
            raise MalformedLLMResponseError(
                "refinement attempted to alter accepted mention source notation "
                f"{accepted_mention.mention_id}"
            )
    for rejected_mention in previous_rejected_mentions:
        if rejected_mention.source_notation.startswith("section-"):
            msg = (
                f"rejected mention {rejected_mention.mention_id} uses section ID "
                "as residue notation"
            )
            raise MalformedLLMResponseError(msg)


def _reconstruct_literature_pockets(
    provider_pockets: list[ExtractedLiteraturePocket],
    accepted_by_id: dict[str, ExtractedResidueMention],
    accepted_ids: set[str],
) -> list[ExtractedLiteraturePocket]:
    pockets: list[ExtractedLiteraturePocket] = []
    assigned_ids: set[str] = set()
    for pocket in provider_pockets:
        mention_ids = [
            mention.mention_id
            for mention in pocket.residue_mentions
            if mention.mention_id in accepted_ids
        ]
        assigned_ids.update(mention_ids)
        mentions = [accepted_by_id[mention_id] for mention_id in mention_ids]
        pockets.append(pocket.model_copy(update={"residue_mentions": mentions}))
    if accepted_ids and assigned_ids != accepted_ids:
        missing = sorted(accepted_ids - assigned_ids, key=_candidate_sort_key)
        raise MalformedLLMResponseError(
            f"refinement left accepted candidates unassigned to pockets: {missing}"
        )
    if accepted_ids and not any(pocket.residue_mentions for pocket in pockets):
        raise MalformedLLMResponseError(
            "refinement accepted mentions but all literature pockets are empty"
        )
    return pockets


def _candidate_sort_key(value: str) -> tuple[int, str]:
    if value.startswith("candidate-"):
        try:
            return (int(value.removeprefix("candidate-")), value)
        except ValueError:
            pass
    return (10**9, value)


def _forbid_extra_properties(schema_part: Any) -> None:
    if isinstance(schema_part, dict):
        if schema_part.get("type") == "object" and "properties" in schema_part:
            schema_part["additionalProperties"] = False
        for value in schema_part.values():
            _forbid_extra_properties(value)
    elif isinstance(schema_part, list):
        for item in schema_part:
            _forbid_extra_properties(item)


def _structured_article_text(article: StructuredArticle, maximum_characters: int) -> str:
    chunks: list[str] = []
    if article.metadata.title:
        chunks.append(f"Title\n{article.metadata.title}")
    for section in article.sections:
        chunks.append(f"[{section.section_id}] {section.title}\n{section.text}")
    text = "\n\n".join(chunks)
    return text[:maximum_characters]
