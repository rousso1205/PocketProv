from pathlib import Path

from pocket_platform.literature.article_cleaner import clean_structured_article, cleaned_text_bytes
from pocket_platform.literature.tei_parser import parse_tei_article

FIXTURE = Path("tests/fixtures/grobid/sample_tei.xml")


def test_excluded_sections_are_removed() -> None:
    article = parse_tei_article(
        FIXTURE.read_bytes(),
        paper_id="paper-1",
        source_artifact_id="grobid:tei:1",
    )

    cleaned, warnings = clean_structured_article(article)

    titles = [section.title for section in cleaned.sections]
    assert "Acknowledgements" not in titles
    assert "References" not in titles
    assert [warning.code for warning in warnings] == [
        "excluded_literature_section",
        "excluded_literature_section",
    ]


def test_cleaning_preserves_scientific_strings() -> None:
    article = parse_tei_article(
        FIXTURE.read_bytes(),
        paper_id="paper-1",
        source_artifact_id="grobid:tei:1",
    )

    cleaned, _ = clean_structured_article(article)
    text = cleaned_text_bytes(cleaned).decode("utf-8")

    for expected in ("Lys85", "Asp133", "Val135", "C-4'", "A:LYS85"):
        assert expected in text
    assert "administrative section" not in text
