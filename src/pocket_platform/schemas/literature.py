"""Schemas for structured literature and residue evidence extraction."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from pocket_platform.schemas.common import Confidence, EvidenceSpan, ResidueIdentity


class PaperMetadata(BaseModel):
    """Bibliographic metadata for a scientific paper."""

    paper_id: str
    title: str | None = None
    doi: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: int | None = None


class StructuredSection(BaseModel):
    """Section extracted from a scientific PDF."""

    section_id: str
    title: str
    text: str
    section_type: str | None = None


class StructuredArticle(BaseModel):
    """GROBID-derived structured article representation."""

    metadata: PaperMetadata
    sections: list[StructuredSection]
    source_artifact_id: str


class PaperRelevance(BaseModel):
    """Paper-level relevance to the requested target and binding-site task."""

    paper_id: str
    is_relevant: bool
    target_matches: bool
    contains_residue_level_binding_evidence: bool
    confidence: Confidence
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    reason: str | None = None


class ExtractedResidueMention(BaseModel):
    """Accepted target-attributed residue mention with supporting text evidence."""

    mention_id: str
    residue: ResidueIdentity
    source_notation: str
    attributed_target: str
    confidence: Confidence
    evidence: EvidenceSpan
    pocket_name: str | None = None


class RejectedResidueMention(BaseModel):
    """Rejected residue-like mention with a required scientific rejection reason."""

    mention_id: str
    source_notation: str
    normalized_residue: ResidueIdentity | None = None
    evidence: EvidenceSpan
    reason: str = Field(min_length=1)
    attributed_target: str | None = None


class ExtractedLiteraturePocket(BaseModel):
    """Binding pocket described in literature, before structural mapping."""

    pocket_id: str
    name: str
    description: str | None = None
    evidence: list[EvidenceSpan] = Field(min_length=1)
    residue_mentions: list[ExtractedResidueMention] = Field(default_factory=list)
    information_type: Literal["literature_supported"] = "literature_supported"


class LiteratureExtractionResult(BaseModel):
    """Raw literature extraction result before refinement."""

    article_id: str
    relevance: PaperRelevance
    pockets: list[ExtractedLiteraturePocket] = Field(default_factory=list)
    rejected_mentions: list[RejectedResidueMention] = Field(default_factory=list)


class LiteratureRefinementResult(BaseModel):
    """Refined literature extraction with accepted and rejected residue mentions."""

    article_id: str
    requested_target: str
    target_aliases: list[str] = Field(default_factory=list)
    accepted_mentions: list[ExtractedResidueMention] = Field(default_factory=list)
    rejected_mentions: list[RejectedResidueMention] = Field(default_factory=list)
    literature_pockets: list[ExtractedLiteraturePocket] = Field(default_factory=list)

    @model_validator(mode="after")
    def accepted_mentions_must_have_evidence(self) -> LiteratureRefinementResult:
        """Protect the audit trail for accepted residue evidence."""

        for mention in self.accepted_mentions:
            if not mention.evidence.text:
                msg = f"accepted mention {mention.mention_id} is missing evidence"
                raise ValueError(msg)
            if mention.attributed_target and not _target_matches(
                mention.attributed_target,
                self.requested_target,
                self.target_aliases,
            ):
                msg = (
                    f"accepted mention {mention.mention_id} is attributed to "
                    f"{mention.attributed_target}, not requested target {self.requested_target}"
                )
                raise ValueError(msg)
        return self


def _target_matches(attributed_target: str, requested_target: str, aliases: list[str]) -> bool:
    allowed = {
        _normalize_target(requested_target),
        *(_normalize_target(alias) for alias in aliases),
    }
    return _normalize_target(attributed_target) in allowed


def _normalize_target(value: str) -> str:
    return value.casefold().replace("-", "").replace("_", "").replace(" ", "")
