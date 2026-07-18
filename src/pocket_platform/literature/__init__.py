"""Scientific PDF parsing support for GROBID-derived structured articles."""

from pocket_platform.literature.article_cleaner import clean_structured_article
from pocket_platform.literature.grobid_client import GrobidClient, GrobidParseResult
from pocket_platform.literature.tei_parser import parse_tei_article

__all__ = [
    "GrobidClient",
    "GrobidParseResult",
    "clean_structured_article",
    "parse_tei_article",
]
