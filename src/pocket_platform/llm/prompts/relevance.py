"""Target-independent prompt contract for paper relevance classification."""

from __future__ import annotations

import json
import re

from pocket_platform.schemas.literature import PaperRelevance, StructuredArticle

EvidenceSnippet = tuple[str, str, str]


def build_relevance_prompt(
    *,
    requested_target: str,
    gene_symbol: str | None,
    uniprot_id: str | None,
    article: StructuredArticle,
    article_text: str,
) -> str:
    """Build a target-independent relevance prompt for cleaned article text."""

    identifiers = _target_identifier_text(requested_target, gene_symbol, uniprot_id)
    allowed_source_ids = _allowed_source_id_text(article)
    evidence_snippets = _evidence_snippet_text(article)
    return f"""Classify whether this cleaned scientific article is relevant to
literature-guided small-molecule binding-pocket analysis.

Requested target:
{identifiers}

Article metadata:
- paper_id: {article.metadata.paper_id}
- title: {article.metadata.title or "unknown"}
- doi: {article.metadata.doi or "unknown"}

Decision criteria:
1. The article must concern the requested protein or a clearly identified construct of it.
2. The article must describe a small-molecule binding site.
3. The article must contain residue-level evidence for that small-molecule site.
   Residue-level evidence means the cited evidence or reason must include
   explicit protein residue notation such as Lys85, Asp133, Val135, or Asn64.

Mark irrelevant when the article is about unrelated proteins, comparison
proteins only, PPI-only regions, DNA/RNA-binding regions, expression tags,
crystallographic notation, generic catalytic descriptions without
small-molecule binding context, purely computational docking claims with no
residue-level evidence, or target mentions without a binding-pocket
description.

Return only strict JSON matching this shape:
{{
  "paper_id": "{article.metadata.paper_id}",
  "is_relevant": true,
  "target_matches": true,
  "contains_residue_level_binding_evidence": true,
  "confidence": 0.0,
  "evidence": [
    {{
      "text": "short exact supporting text span from the cleaned article",
      "source_id": "section_id from the cleaned article",
      "section_title": "section title",
      "start_char": null,
      "end_char": null
    }}
  ],
  "reason": "brief decision rationale"
}}

paper_id requirements:
- paper_id must exactly equal: {article.metadata.paper_id}
- Do not use placeholders such as paper-1 unless that is the exact article
  paper_id above.

Positive decisions require at least one evidence span. Do not extract residue
lists or perform residue-level target attribution.

Confidence requirements:
- confidence is a normalized decimal in the inclusive range 0.0 to 1.0.
- Valid examples: 0.0, 0.5, 0.95, 1.0.
- Invalid examples: 50, 95, 100.
- Never use percentage values.

Evidence requirements:
- evidence must be an array of EvidenceSpan objects.
- Plain evidence strings are invalid.
- Use the exact EvidenceSpan field names: text, source_id, section_title,
  start_char, end_char.
- evidence.text must be copied exactly from the cleaned article.
- evidence.text must be an exact contiguous substring copied from the cleaned
  article, with no paraphrasing or punctuation changes.
- source_id must be one of the StructuredArticle section IDs listed in the
  cleaned article text.
- source_id must exactly equal one value from this allowed source-ID list:
{allowed_source_ids}
- Do not invent labels such as section1, paragraph1, or structuredarticle:section1.
- evidence text must be copied exactly from the referenced section.
- Prefer evidence.text values from this copyable exact-span list:
{evidence_snippets}
- The copyable list is only a source for exact text. Choose spans that satisfy
  the decision criteria; do not cite accession-number, deposition, reference,
  or acknowledgement text as evidence unless it contains residue-level
  small-molecule binding-site evidence.
- If contains_residue_level_binding_evidence is true, at least one evidence
  span or the reason must contain explicit protein residue notation such as
  Lys85, Asp133, Val135, or Asn64.
- When the JSON schema lists allowed values for EvidenceSpan.text, choose an
  exact allowed value that contains explicit protein residue notation whenever
  such a value exists.

Cleaned article text:
{article_text}"""


def build_relevance_repair_prompt(
    *,
    requested_target: str,
    article: StructuredArticle,
    invalid_response: str,
    validation_error: str,
    response_schema: dict[str, object] | None = None,
) -> str:
    """Build a schema-repair prompt without changing the scientific task."""

    schema = json.dumps(
        response_schema or PaperRelevance.model_json_schema(),
        indent=2,
        sort_keys=True,
    )
    allowed_source_ids = _allowed_source_id_text(article)
    article_sections = _article_section_text(article)
    evidence_snippets = _evidence_snippet_text(article)
    return f"""Repair the previous relevance-classification response so it is
strict JSON for the requested target: {requested_target}.

Article paper_id: {article.metadata.paper_id}

Validation errors:
{validation_error}

Required PaperRelevance JSON schema:
{schema}

Complete allowed source-ID list:
{allowed_source_ids}

Article section text for evidence repair:
{article_sections}

Copyable exact evidence spans by section:
{evidence_snippets}

Previous invalid response:
{invalid_response}

Return only a JSON object with fields:
paper_id, is_relevant, target_matches, contains_residue_level_binding_evidence,
confidence, evidence, reason.

paper_id must exactly equal: {article.metadata.paper_id}. If the previous
response used a placeholder or another article ID, replace it with this exact
paper_id. Do not change the scientific relevance decision unless required for
schema validity.

The required confidence range is 0.0 <= confidence <= 1.0. If confidence was
returned as a percentage-style value such as 50, 95, or 100, convert it to a
normalized decimal such as 0.5, 0.95, or 1.0. Never use percentage values.

If evidence was returned as plain strings, convert each string into an
EvidenceSpan object using the exact field names: text, source_id, section_title,
start_char, end_char. Use source_id values from the existing StructuredArticle
sections. Do not change evidence or the scientific relevance decision unless
required for schema validity.

If evidence source_id values were invented, such as section1, paragraph1, or
structuredarticle:section1, replace them with the exact article section ID from
the allowed source-ID list containing the quoted evidence text. evidence.text
must be an exact contiguous substring from the referenced Article section text
above. Do not paraphrase, normalize capitalization, add or remove punctuation,
or rewrite symbols. If the previous evidence text is a paraphrase, replace it
with the closest exact supporting span copied from the Copyable exact evidence
spans list or article section text.
Application code will not substitute source IDs or evidence text. If evidence
cannot be assigned to an allowed section ID with exact copied text, return a
schema-valid irrelevant decision rather than fabricating provenance.
The copyable list is only a source for exact text. Choose spans that satisfy
the decision criteria; do not cite accession-number, deposition, reference, or
acknowledgement text as evidence unless it contains residue-level
small-molecule binding-site evidence.
If contains_residue_level_binding_evidence is true, at least one evidence span
or the reason must contain explicit protein residue notation such as Lys85,
Asp133, Val135, or Asn64. If the article has no such exact copied span, return
a schema-valid irrelevant decision rather than fabricating residue-level
evidence.
When the JSON schema lists allowed values for EvidenceSpan.text, choose an
exact allowed value that contains explicit protein residue notation whenever
such a value exists.

Positive decisions require at least one evidence span. Do not add pocket
residues or perform residue-level target attribution."""


def _target_identifier_text(
    requested_target: str,
    gene_symbol: str | None,
    uniprot_id: str | None,
) -> str:
    lines = [f"- target_name: {requested_target}"]
    if gene_symbol:
        lines.append(f"- gene_symbol: {gene_symbol}")
    if uniprot_id:
        lines.append(f"- uniprot_id: {uniprot_id}")
    return "\n".join(lines)


def _allowed_source_id_text(article: StructuredArticle) -> str:
    return "\n".join(
        f"- {section.section_id}: {section.title}"
        for section in article.sections
    )


def article_evidence_snippets(article: StructuredArticle) -> list[EvidenceSnippet]:
    """Return exact copyable evidence spans grouped by article section."""

    snippets: list[EvidenceSnippet] = []
    seen: set[tuple[str, str]] = set()
    for section in article.sections:
        for text in _section_snippets(section.text):
            key = (section.section_id, text)
            if key not in seen:
                snippets.append((section.section_id, section.title, text))
                seen.add(key)
    return snippets


def _article_section_text(article: StructuredArticle) -> str:
    return "\n\n".join(
        f"[{section.section_id}] {section.title}\n{section.text}"
        for section in article.sections
    )


def _evidence_snippet_text(article: StructuredArticle) -> str:
    snippets = article_evidence_snippets(article)
    if not snippets:
        return "- none"
    return "\n".join(
        f"- [{source_id}] {title}: {text}"
        for source_id, title, text in snippets
    )


def _section_snippets(text: str) -> list[str]:
    snippets: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            snippets.extend(_sentence_snippets(stripped))
    if text.strip() and not snippets:
        snippets.extend(_sentence_snippets(text.strip()))
    return snippets


def _sentence_snippets(text: str) -> list[str]:
    matches = re.finditer(r".+?(?:[.!?](?=\s|$)|$)", text)
    return [match.group(0).strip() for match in matches if match.group(0).strip()]
