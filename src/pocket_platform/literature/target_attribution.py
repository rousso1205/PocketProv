"""Clause-level target attribution for retained literature residue mentions."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from pocket_platform.config import LLMSettings
from pocket_platform.literature.residue_filter import filter_extracted_residues
from pocket_platform.llm.base import LLMClient, LLMRequest
from pocket_platform.llm.prompts.target_attribution import build_target_attribution_prompt
from pocket_platform.schemas.literature import (
    ExtractedResidueMention,
    LiteratureExtractionResult,
    LiteratureRefinementResult,
    RejectedResidueMention,
)

COMPARISON_MARKERS = (
    "whereas",
    "while",
    "compared with",
    "unlike",
    "in contrast",
)


@dataclass(frozen=True)
class AttributionDecision:
    """Clause-level attribution decision for one residue mention."""

    mention: ExtractedResidueMention
    attributed_target: str | None
    matches_requested_target: bool
    confidence: float
    supporting_clause: str
    retain: bool
    rejection_reason: str | None = None


@dataclass
class ClauseTargetAttributor:
    """Attribute retained residue mentions to targets using clause context."""

    requested_target: str
    target_aliases: list[str]
    settings: LLMSettings
    llm_client: LLMClient | None = None
    last_invalid_response: str | None = None

    def attribute_extraction(
        self,
        extraction: LiteratureExtractionResult,
    ) -> LiteratureRefinementResult:
        """Filter residue artifacts and reject comparison-protein mentions."""

        filtered = filter_extracted_residues(extraction)
        accepted: list[ExtractedResidueMention] = []
        rejected: list[RejectedResidueMention] = list(filtered.rejected_mentions)

        for mention in filtered.retained_mentions:
            decision = self.attribute_mention(mention)
            if decision.retain:
                accepted.append(
                    mention.model_copy(
                        update={
                            "attributed_target": (
                                decision.attributed_target or self.requested_target
                            )
                        }
                    )
                )
                continue
            rejected.append(
                RejectedResidueMention(
                    mention_id=f"comparison-{mention.mention_id}",
                    source_notation=mention.source_notation,
                    normalized_residue=mention.residue,
                    evidence=mention.evidence,
                    reason=decision.rejection_reason or "comparison_protein_residue",
                    attributed_target=decision.attributed_target,
                )
            )

        return LiteratureRefinementResult(
            article_id=extraction.article_id,
            requested_target=self.requested_target,
            target_aliases=self.target_aliases,
            accepted_mentions=accepted,
            rejected_mentions=rejected,
            literature_pockets=extraction.pockets,
        )

    def attribute_mention(self, mention: ExtractedResidueMention) -> AttributionDecision:
        """Attribute a single mention using its supporting clause."""

        clause = _supporting_clause(mention.evidence.text, mention.source_notation)
        deterministic = _deterministic_attribution(
            source_notation=mention.source_notation,
            clause=clause,
            requested_target=self.requested_target,
            target_aliases=self.target_aliases,
        )
        if deterministic is not None:
            return _decision_from_target(
                mention,
                clause,
                deterministic,
                self.requested_target,
                self.target_aliases,
            )
        if self.llm_client is None:
            return AttributionDecision(
                mention=mention,
                attributed_target=None,
                matches_requested_target=False,
                confidence=0.0,
                supporting_clause=clause,
                retain=False,
                rejection_reason="ambiguous_target_attribution",
            )
        return self._llm_verification(mention, clause)

    def _llm_verification(
        self,
        mention: ExtractedResidueMention,
        clause: str,
    ) -> AttributionDecision:
        if self.llm_client is None:
            return _ambiguous_decision(mention, clause, "no_llm_client")
        response = self.llm_client.generate(
            LLMRequest(
                prompt=build_target_attribution_prompt(
                    requested_target=self.requested_target,
                    target_aliases=self.target_aliases,
                    source_notation=mention.source_notation,
                    supporting_clause=clause,
                ),
                json_response_mode=True,
                request_metadata={
                    "stage": "target_attribution_verification",
                    "source_notation": mention.source_notation,
                },
            )
        )
        try:
            parsed = json.loads(response.raw_text)
        except json.JSONDecodeError as error:
            self.last_invalid_response = response.raw_text
            return _ambiguous_decision(mention, clause, str(error))
        if not isinstance(parsed, dict):
            self.last_invalid_response = response.raw_text
            return _ambiguous_decision(mention, clause, "provider response was not an object")
        return _decision_from_llm_response(
            mention,
            clause,
            parsed,
            self.requested_target,
            self.target_aliases,
        )


def attribute_extraction_targets(
    *,
    extraction: LiteratureExtractionResult,
    requested_target: str,
    target_aliases: list[str],
    settings: LLMSettings,
    llm_client: LLMClient | None = None,
) -> LiteratureRefinementResult:
    """Convenience function for filtering and clause-level target attribution."""

    return ClauseTargetAttributor(
        requested_target=requested_target,
        target_aliases=target_aliases,
        settings=settings,
        llm_client=llm_client,
    ).attribute_extraction(extraction)


def _deterministic_attribution(
    *,
    source_notation: str,
    clause: str,
    requested_target: str,
    target_aliases: list[str],
) -> str | None:
    segments = _comparison_segments(clause)
    mention_index = _casefold_find(clause, source_notation)
    if mention_index < 0:
        mention_index = 0
    segment = _segment_containing_index(segments, mention_index)
    target = _nearest_target_before_mention(
        segment.text,
        source_notation,
        requested_target,
        target_aliases,
    )
    if target:
        return target
    targets = _targets_in_text(segment.text, requested_target, target_aliases)
    if len(targets) == 1:
        return targets[0]
    return None


@dataclass(frozen=True)
class _Segment:
    text: str
    start: int
    end: int


def _comparison_segments(clause: str) -> list[_Segment]:
    marker_pattern = "|".join(re.escape(marker) for marker in COMPARISON_MARKERS)
    matches = list(re.finditer(rf"\b({marker_pattern})\b", clause, re.I))
    if not matches:
        return [_Segment(clause, 0, len(clause))]
    segments: list[_Segment] = []
    start = 0
    for match in matches:
        if match.start() > start:
            segments.append(_Segment(clause[start:match.start()].strip(), start, match.start()))
        start = match.end()
    if start < len(clause):
        segments.append(_Segment(clause[start:].strip(), start, len(clause)))
    return [segment for segment in segments if segment.text]


def _segment_containing_index(segments: list[_Segment], index: int) -> _Segment:
    for segment in segments:
        if segment.start <= index <= segment.end:
            return segment
    return segments[-1]


def _nearest_target_before_mention(
    text: str,
    source_notation: str,
    requested_target: str,
    target_aliases: list[str],
) -> str | None:
    mention_index = _casefold_find(text, source_notation)
    prefix = text[:mention_index] if mention_index >= 0 else text
    candidates = _target_occurrences(prefix, requested_target, target_aliases)
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[1])[0]


def _targets_in_text(
    text: str,
    requested_target: str,
    target_aliases: list[str],
) -> list[str]:
    occurrences = _target_occurrences(text, requested_target, target_aliases)
    return list(dict.fromkeys(target for target, _ in occurrences))


def _target_occurrences(
    text: str,
    requested_target: str,
    target_aliases: list[str],
) -> list[tuple[str, int]]:
    candidates = [
        (requested_target, requested_target),
        *((requested_target, alias) for alias in target_aliases),
    ]
    candidates.extend(
        (known, known) for known in _known_comparison_targets(requested_target, target_aliases)
    )
    occurrences: list[tuple[str, int]] = []
    normalized_text = _normalize_target_text(text)
    for canonical, alias in candidates:
        normalized_alias = _normalize_target_text(alias)
        index = normalized_text.find(normalized_alias)
        if index >= 0:
            occurrences.append((canonical, index))
    return occurrences


def _known_comparison_targets(requested_target: str, aliases: list[str]) -> set[str]:
    known = {"DAPK1", "CDK2", "ERK2", "P38", "JNK1"}
    requested_normalized = {
        _normalize_target_text(requested_target),
        *(_normalize_target_text(alias) for alias in aliases),
    }
    return {
        target for target in known if _normalize_target_text(target) not in requested_normalized
    }


def _decision_from_target(
    mention: ExtractedResidueMention,
    clause: str,
    attributed_target: str,
    requested_target: str,
    target_aliases: list[str],
) -> AttributionDecision:
    matches = _target_matches(attributed_target, requested_target, target_aliases)
    return AttributionDecision(
        mention=mention,
        attributed_target=attributed_target,
        matches_requested_target=matches,
        confidence=0.9,
        supporting_clause=clause,
        retain=matches,
        rejection_reason=None if matches else "comparison_protein_residue",
    )


def _decision_from_llm_response(
    mention: ExtractedResidueMention,
    clause: str,
    parsed: dict[str, Any],
    requested_target: str,
    target_aliases: list[str],
) -> AttributionDecision:
    attributed = parsed.get("attributed_target")
    if attributed is not None and not isinstance(attributed, str):
        return _ambiguous_decision(mention, clause, "invalid attributed_target")
    matches = bool(parsed.get("matches_requested_target"))
    confidence = parsed.get("confidence", 0.0)
    if not isinstance(confidence, int | float):
        confidence = 0.0
    if attributed and _target_matches(attributed, requested_target, target_aliases):
        matches = True
    return AttributionDecision(
        mention=mention,
        attributed_target=attributed,
        matches_requested_target=matches,
        confidence=max(0.0, min(float(confidence), 1.0)),
        supporting_clause=clause,
        retain=matches,
        rejection_reason=None if matches else "ambiguous_target_attribution",
    )


def _ambiguous_decision(
    mention: ExtractedResidueMention,
    clause: str,
    reason: str,
) -> AttributionDecision:
    return AttributionDecision(
        mention=mention,
        attributed_target=None,
        matches_requested_target=False,
        confidence=0.0,
        supporting_clause=clause,
        retain=False,
        rejection_reason=f"ambiguous_target_attribution:{reason}",
    )


def _supporting_clause(text: str, source_notation: str) -> str:
    index = _casefold_find(text, source_notation)
    if index < 0:
        return " ".join(text.split())
    left_candidates = [text.rfind(mark, 0, index) for mark in ".;\n"]
    right_candidates = [text.find(mark, index) for mark in ".;\n"]
    left = max([candidate for candidate in left_candidates if candidate >= 0], default=0)
    right = min([candidate for candidate in right_candidates if candidate >= 0], default=len(text))
    if left > 0:
        left += 1
    return " ".join(text[left:right].split())


def _casefold_find(text: str, needle: str) -> int:
    return text.casefold().find(needle.casefold())


def _target_matches(attributed_target: str, requested_target: str, aliases: list[str]) -> bool:
    allowed = {
        _normalize_target_text(requested_target),
        *(_normalize_target_text(alias) for alias in aliases),
    }
    return _normalize_target_text(attributed_target) in allowed


def _normalize_target_text(value: str) -> str:
    return value.casefold().replace("-", "").replace("_", "").replace(" ", "").replace("β", "b")
