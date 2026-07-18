"""Target-independent prompt contract for paper relevance classification."""

from __future__ import annotations

from pocket_platform.schemas.literature import StructuredArticle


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

Positive decisions require at least one evidence span. Do not extract residue
lists or perform residue-level target attribution.

Cleaned article text:
{article_text}"""


def build_relevance_repair_prompt(
    *,
    requested_target: str,
    article: StructuredArticle,
    invalid_response: str,
    validation_error: str,
) -> str:
    """Build a schema-repair prompt without changing the scientific task."""

    return f"""Repair the previous relevance-classification response so it is
strict JSON for the requested target: {requested_target}.

Article paper_id: {article.metadata.paper_id}

Validation problem:
{validation_error}

Previous invalid response:
{invalid_response}

Return only a JSON object with fields:
paper_id, is_relevant, target_matches, contains_residue_level_binding_evidence,
confidence, evidence, reason.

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
