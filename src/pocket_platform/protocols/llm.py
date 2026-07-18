"""LLM protocol interfaces for relevance, extraction, and refinement."""

from __future__ import annotations

from typing import Protocol

from pocket_platform.schemas.literature import (
    LiteratureExtractionResult,
    LiteratureRefinementResult,
    PaperRelevance,
    StructuredArticle,
)


class LiteratureLLM(Protocol):
    """Protocol for target-aware literature interpretation."""

    def classify_relevance(self, article: StructuredArticle, target_name: str) -> PaperRelevance:
        """Classify whether an article contains target residue-level pocket evidence."""
        ...

    def extract_pockets(
        self,
        article: StructuredArticle,
        target_name: str,
    ) -> LiteratureExtractionResult:
        """Extract literature-defined pockets and residue mentions."""
        ...

    def refine_extraction(
        self,
        extraction: LiteratureExtractionResult,
        target_name: str,
    ) -> LiteratureRefinementResult:
        """Refine extracted pockets and reject invalid mentions."""
        ...
