"""Cleaning of structured article sections before downstream literature tasks."""

from __future__ import annotations

import re

from pocket_platform.schemas.common import FileArtifact, WarningRecord
from pocket_platform.schemas.literature import StructuredArticle, StructuredSection

EXCLUDED_SECTION_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"^references?$",
        r"^acknowledg(e)?ments?$",
        r"^funding$",
        r"^author contributions?$",
        r"^conflicts? of interest$",
        r"^competing interests?$",
    )
)


def clean_structured_article(
    article: StructuredArticle,
) -> tuple[StructuredArticle, list[WarningRecord]]:
    """Remove non-evidence administrative sections without rewriting content.

    Residue notation, protein names, ligand names, chain identifiers, figure
    captions, and table captions are preserved exactly as provided by the TEI
    parser's structured sections.
    """

    retained_sections: list[StructuredSection] = []
    warnings: list[WarningRecord] = []
    for section in article.sections:
        if _is_excluded_section(section):
            warnings.append(
                WarningRecord(
                    code="excluded_literature_section",
                    message=f"Excluded section from cleaned article: {section.title}",
                    severity="info",
                    related_id=section.section_id,
                )
            )
            continue
        retained_sections.append(section)

    cleaned = article.model_copy(update={"sections": retained_sections})
    return cleaned, warnings


def cleaned_text_bytes(article: StructuredArticle) -> bytes:
    """Serialize cleaned structured text without summarizing or changing tokens."""

    chunks: list[str] = []
    if article.metadata.title:
        chunks.append(article.metadata.title)
    for section in article.sections:
        chunks.append(f"{section.title}\n{section.text}")
    return "\n\n".join(chunks).encode("utf-8")


def cleaned_text_artifact_provenance(raw_tei_artifact: FileArtifact) -> str:
    """Describe cleaned-text provenance without embedding article contents."""

    source_id = raw_tei_artifact.artifact_id or "unknown"
    return f"cleaned structured text derived from raw TEI artifact {source_id}"


def _is_excluded_section(section: StructuredSection) -> bool:
    normalized_title = " ".join(section.title.split())
    return any(pattern.search(normalized_title) for pattern in EXCLUDED_SECTION_PATTERNS)
