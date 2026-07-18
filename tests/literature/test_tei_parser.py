from pathlib import Path

import pytest

from pocket_platform.exceptions import MalformedTeiXmlError, NonTeiXmlError
from pocket_platform.literature.tei_parser import parse_tei_article

FIXTURE = Path("tests/fixtures/grobid/sample_tei.xml")


def test_title_and_abstract_parsing() -> None:
    article = parse_tei_article(
        FIXTURE.read_bytes(),
        paper_id="paper-1",
        source_artifact_id="grobid:tei:1",
    )

    assert article.metadata.title == "Kinase pocket observations"
    assert article.metadata.doi == "10.1234/example"
    assert article.metadata.year == 2024
    assert article.sections[0].section_type == "abstract"
    assert "Lys85 and Asp133" in article.sections[0].text


def test_ordered_sections_and_captions_are_preserved() -> None:
    article = parse_tei_article(
        FIXTURE.read_bytes(),
        paper_id="paper-1",
        source_artifact_id="grobid:tei:1",
    )

    section_types = [section.section_type for section in article.sections]
    assert section_types == [
        "abstract",
        "body",
        "body",
        "figure_caption",
        "table_caption",
        "body",
        "body",
    ]
    combined_text = "\n".join(section.text for section in article.sections)
    for expected in ("Lys85", "Asp133", "Val135", "C-4'", "A:LYS85"):
        assert expected in combined_text


def test_malformed_xml_is_rejected() -> None:
    with pytest.raises(MalformedTeiXmlError):
        parse_tei_article(b"<TEI>", paper_id="paper-1", source_artifact_id="source")


def test_non_tei_xml_is_rejected() -> None:
    with pytest.raises(NonTeiXmlError):
        parse_tei_article(b"<article />", paper_id="paper-1", source_artifact_id="source")
