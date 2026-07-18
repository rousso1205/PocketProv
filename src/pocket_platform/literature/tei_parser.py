"""Deterministic TEI XML parsing for GROBID full-text output."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, TypeAlias, cast

from lxml import etree

from pocket_platform.exceptions import MalformedTeiXmlError, NonTeiXmlError
from pocket_platform.schemas.literature import PaperMetadata, StructuredArticle, StructuredSection

TEI_NS = "http://www.tei-c.org/ns/1.0"
NS = {"tei": TEI_NS}
XMLParser = etree.XMLParser
Element: TypeAlias = Any


def parse_tei_article(
    tei_xml: bytes | str,
    *,
    paper_id: str,
    source_artifact_id: str,
) -> StructuredArticle:
    """Parse GROBID TEI into the locked structured-article schema.

    The parser preserves document order for abstract, body paragraphs, figure
    captions, and table captions. It does not summarize, classify relevance, or
    interpret residue-level biology.
    """

    root = parse_tei_root(tei_xml)
    metadata = PaperMetadata(
        paper_id=paper_id,
        title=_first_text(root, ".//tei:titleStmt/tei:title"),
        doi=_first_text(root, ".//tei:idno[@type='DOI']"),
        authors=_authors(root),
        year=_year(root),
    )
    sections = [*_abstract_sections(root), *_body_sections(root)]
    return StructuredArticle(
        metadata=metadata,
        sections=sections,
        source_artifact_id=source_artifact_id,
    )


def parse_tei_root(tei_xml: bytes | str) -> Element:
    """Parse XML bytes and require a TEI root element."""

    try:
        root = cast(
            Element,
            etree.fromstring(
                tei_xml.encode("utf-8") if isinstance(tei_xml, str) else tei_xml,
                parser=XMLParser(resolve_entities=False, no_network=True, recover=False),
            ),
        )
    except etree.XMLSyntaxError as error:
        raise MalformedTeiXmlError("GROBID response is malformed XML") from error

    root_name = etree.QName(root)
    if root_name.localname != "TEI" or root_name.namespace != TEI_NS:
        raise NonTeiXmlError("GROBID response XML root is not TEI")
    return root


def _abstract_sections(root: Element) -> Iterable[StructuredSection]:
    abstract = root.find(".//tei:profileDesc/tei:abstract", namespaces=NS)
    if abstract is None:
        return []
    text = _joined_texts(abstract.xpath(".//tei:p", namespaces=NS))
    if not text:
        text = _text_content(abstract)
    if not text:
        return []
    return [
        StructuredSection(
            section_id="abstract-0001",
            title="Abstract",
            text=text,
            section_type="abstract",
        )
    ]


def _body_sections(root: Element) -> list[StructuredSection]:
    body = root.find(".//tei:text/tei:body", namespaces=NS)
    if body is None:
        return []

    sections: list[StructuredSection] = []
    counter = 1
    for element in body.iter():
        if element is body:
            continue
        local_name = str(etree.QName(element).localname)
        if local_name == "div":
            section = _section_from_div(element, counter)
        elif local_name == "figure":
            section = _caption_section(element, counter, "figure_caption")
        elif local_name == "table":
            section = _caption_section(element, counter, "table_caption")
        else:
            section = None

        if section is not None:
            sections.append(section)
            counter += 1
    return sections


def _section_from_div(element: Element, counter: int) -> StructuredSection | None:
    heading = _first_child_text(element, "head") or f"Section {counter}"
    paragraphs = [
        _text_content(item)
        for item in element.xpath("./tei:p", namespaces=NS)
        if _text_content(item)
    ]
    if not paragraphs:
        return None
    return StructuredSection(
        section_id=f"section-{counter:04d}",
        title=heading,
        text="\n\n".join(paragraphs),
        section_type="body",
    )


def _caption_section(
    element: Element,
    counter: int,
    section_type: str,
) -> StructuredSection | None:
    label = _first_child_text(element, "label")
    heading = _first_child_text(element, "head")
    caption = _first_child_text(element, "figDesc")
    if not caption:
        caption = _joined_texts(element.xpath("./tei:p", namespaces=NS))
    if not caption:
        return None
    title_parts = [part for part in (label, heading) if part]
    title = " ".join(title_parts) if title_parts else section_type.replace("_", " ").title()
    return StructuredSection(
        section_id=f"{section_type}-{counter:04d}",
        title=title,
        text=caption,
        section_type=section_type,
    )


def _authors(root: Element) -> list[str]:
    names: list[str] = []
    for author in root.xpath(".//tei:sourceDesc//tei:author", namespaces=NS):
        name = _text_content(author)
        if name:
            names.append(name)
    return names


def _year(root: Element) -> int | None:
    date_text = _first_text(root, ".//tei:publicationStmt/tei:date")
    if not date_text:
        return None
    match = re.search(r"\b(\d{4})\b", date_text)
    return int(match.group(1)) if match else None


def _first_text(root: Element, xpath: str) -> str | None:
    results = cast(list[Any], root.xpath(xpath, namespaces=NS))
    for result in results:
        text = _text_content(result) if isinstance(result, etree._Element) else str(result)
        if text:
            return text
    return None


def _first_child_text(element: Element, child_name: str) -> str | None:
    child = element.find(f"./tei:{child_name}", namespaces=NS)
    if child is None:
        return None
    return _text_content(child)


def _joined_texts(elements: Iterable[Element]) -> str:
    return "\n\n".join(text for element in elements if (text := _text_content(element)))


def _text_content(element: Element) -> str:
    return _normalize_text("".join(cast(Iterable[str], element.itertext())))


def _normalize_text(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()
