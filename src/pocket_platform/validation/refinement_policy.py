"""Target-independent validation policy for unusable LLM refinement output."""

from __future__ import annotations

from pydantic import BaseModel, Field

from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureExtractionResult,
    LiteratureRefinementResult,
)


class RefinementFallbackAudit(BaseModel):
    """Audit record for an explicitly invoked deterministic refinement fallback."""

    refinement_stage_status: str = "not_run"
    refinement_output_usable: bool = False
    fallback_policy_invoked: bool = False
    fallback_policy_name: str | None = None
    fallback_reason: str | None = None
    fallback_source_stage: str | None = None
    preserved_candidate_ids: list[str] = Field(default_factory=list)
    preserved_pocket_ids: list[str] = Field(default_factory=list)
    accepted_count_before_refinement: int = 0
    accepted_count_after_refinement: int = 0
    rejected_state_preserved: bool = False


def apply_refinement_preservation_policy(
    *,
    llm_refinement: LiteratureRefinementResult,
    extraction: LiteratureExtractionResult,
    attribution: LiteratureRefinementResult,
    policy_name: str = "target_attribution_preservation",
    fallback_source_stage: str = "target_attribution_and_initial_extraction",
) -> tuple[LiteratureRefinementResult, RefinementFallbackAudit]:
    """Use LLM refinement only when it preserves validated residue ownership.

    The LLM is allowed to refine accepted pocket grouping, but rejected mentions
    are application-owned audit records. When the LLM output is unusable, this
    policy restores accepted candidate-backed target attributions and copies the
    rejected audit collection byte-for-byte from the prior attribution stage.
    """

    usable, fallback_reason = refinement_output_usable(llm_refinement, attribution)
    audit = RefinementFallbackAudit(
        refinement_stage_status="completed",
        refinement_output_usable=usable,
        fallback_policy_invoked=not usable,
        fallback_policy_name=None if usable else policy_name,
        fallback_reason=None if usable else fallback_reason,
        fallback_source_stage=None if usable else fallback_source_stage,
        accepted_count_before_refinement=len(attribution.accepted_mentions),
        accepted_count_after_refinement=len(llm_refinement.accepted_mentions),
        rejected_state_preserved=_same_rejected_records(
            llm_refinement,
            attribution,
        ),
    )
    if usable:
        audit.preserved_candidate_ids = [
            item.mention_id for item in llm_refinement.accepted_mentions
        ]
        audit.preserved_pocket_ids = [
            pocket.pocket_id for pocket in llm_refinement.literature_pockets
        ]
        return llm_refinement, audit

    fallback = build_deterministic_refinement_fallback(
        extraction=extraction,
        attribution=attribution,
    )
    audit.accepted_count_after_refinement = len(fallback.accepted_mentions)
    audit.rejected_state_preserved = _same_rejected_records(fallback, attribution)
    audit.preserved_candidate_ids = [item.mention_id for item in fallback.accepted_mentions]
    audit.preserved_pocket_ids = [pocket.pocket_id for pocket in fallback.literature_pockets]
    return fallback, audit


def apply_refinement_exception_fallback(
    *,
    extraction: LiteratureExtractionResult,
    attribution: LiteratureRefinementResult,
    refinement_stage_status: str,
    fallback_reason: str,
    policy_name: str,
    fallback_source_stage: str,
) -> tuple[LiteratureRefinementResult, RefinementFallbackAudit]:
    """Build an explicit deterministic fallback when refinement produced no usable result."""

    fallback = build_deterministic_refinement_fallback(
        extraction=extraction,
        attribution=attribution,
    )
    audit = RefinementFallbackAudit(
        refinement_stage_status=refinement_stage_status,
        refinement_output_usable=False,
        fallback_policy_invoked=True,
        fallback_policy_name=policy_name,
        fallback_reason=fallback_reason,
        fallback_source_stage=fallback_source_stage,
        preserved_candidate_ids=[item.mention_id for item in fallback.accepted_mentions],
        preserved_pocket_ids=[pocket.pocket_id for pocket in fallback.literature_pockets],
        accepted_count_before_refinement=len(attribution.accepted_mentions),
        accepted_count_after_refinement=len(fallback.accepted_mentions),
        rejected_state_preserved=_same_rejected_records(fallback, attribution),
    )
    return fallback, audit


def refinement_output_usable(
    refinement: LiteratureRefinementResult,
    attribution: LiteratureRefinementResult,
) -> tuple[bool, str | None]:
    """Return whether LLM refinement can be used without provenance breakage."""

    accepted_ids = {item.mention_id for item in refinement.accepted_mentions}
    trusted_ids = {item.mention_id for item in attribution.accepted_mentions}
    rejected_ids = rejected_candidate_ids(attribution)
    if not accepted_ids:
        return False, "no_valid_candidate_assignments"
    if accepted_ids - trusted_ids:
        return False, "invented_candidate_ids"
    if accepted_ids & rejected_ids:
        return False, "comparison_target_conflict"
    assigned_ids = {
        mention.mention_id
        for pocket in refinement.literature_pockets
        for mention in pocket.residue_mentions
    }
    if not assigned_ids:
        return False, "empty_pocket_membership"
    if assigned_ids - accepted_ids:
        return False, "invented_candidate_ids"
    if accepted_ids - assigned_ids:
        return False, "empty_pocket_membership"
    return True, None


def build_deterministic_refinement_fallback(
    *,
    extraction: LiteratureExtractionResult,
    attribution: LiteratureRefinementResult,
) -> LiteratureRefinementResult:
    """Build a deterministic refinement from validated target attribution."""

    accepted_by_id = {item.mention_id: item for item in attribution.accepted_mentions}
    rejected_ids = rejected_candidate_ids(attribution)
    accepted_ids = [
        mention_id
        for mention_id in accepted_by_id
        if mention_id.startswith("candidate-") and mention_id not in rejected_ids
    ]
    accepted_id_set = set(accepted_ids)
    pockets = _fallback_pockets_from_extraction(
        extraction=extraction,
        accepted_by_id=accepted_by_id,
        accepted_ids=accepted_id_set,
    )
    if not pockets and accepted_ids:
        pockets = [_generic_fallback_pocket(accepted_by_id, accepted_ids)]
    return LiteratureRefinementResult(
        article_id=attribution.article_id,
        requested_target=attribution.requested_target,
        target_aliases=attribution.target_aliases,
        accepted_mentions=[accepted_by_id[mention_id] for mention_id in accepted_ids],
        rejected_mentions=list(attribution.rejected_mentions),
        literature_pockets=pockets,
    )


def rejected_candidate_ids(refinement: LiteratureRefinementResult) -> set[str]:
    """Return rejected IDs plus original IDs encoded by deterministic wrappers."""

    rejected_ids: set[str] = set()
    for mention in refinement.rejected_mentions:
        rejected_ids.add(mention.mention_id)
        if mention.mention_id.startswith("comparison-"):
            rejected_ids.add(mention.mention_id.removeprefix("comparison-"))
        if mention.mention_id.startswith("rejected-"):
            rejected_ids.add(mention.mention_id.removeprefix("rejected-"))
    return rejected_ids


def _fallback_pockets_from_extraction(
    *,
    extraction: LiteratureExtractionResult,
    accepted_by_id: dict[str, ExtractedResidueMention],
    accepted_ids: set[str],
) -> list[ExtractedLiteraturePocket]:
    pockets: list[ExtractedLiteraturePocket] = []
    for pocket in extraction.pockets:
        mention_ids = [
            mention.mention_id
            for mention in pocket.residue_mentions
            if mention.mention_id in accepted_ids
        ]
        if not mention_ids:
            continue
        pockets.append(
            pocket.model_copy(
                update={
                    "residue_mentions": [
                        accepted_by_id[mention_id] for mention_id in mention_ids
                    ]
                }
            )
        )
    return pockets


def _generic_fallback_pocket(
    accepted_by_id: dict[str, ExtractedResidueMention],
    accepted_ids: list[str],
) -> ExtractedLiteraturePocket:
    accepted_mentions = [accepted_by_id[mention_id] for mention_id in accepted_ids]
    evidence = [accepted_mentions[0].evidence] if accepted_mentions else []
    return ExtractedLiteraturePocket(
        pocket_id="deterministic-fallback-pocket-1",
        name="Literature-supported binding pocket",
        description=(
            "Deterministic fallback preserving target-attributed "
            "candidate-backed residue evidence."
        ),
        evidence=evidence,
        residue_mentions=accepted_mentions,
    )


def _same_rejected_records(
    first: LiteratureRefinementResult,
    second: LiteratureRefinementResult,
) -> bool:
    return [item.model_dump_json() for item in first.rejected_mentions] == [
        item.model_dump_json() for item in second.rejected_mentions
    ]
