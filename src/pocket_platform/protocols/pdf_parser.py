"""Protocol for scientific PDF-to-structured-text parsers."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pocket_platform.schemas.literature import StructuredArticle


class ScientificPdfParser(Protocol):
    """Protocol for tools such as GROBID."""

    def parse_pdf(self, pdf_path: Path, source_id: str) -> StructuredArticle:
        """Convert a PDF into structured article text."""
        ...
