"""Target-independent prompt contract for literature pocket extraction."""

from __future__ import annotations

import json
import re

from pocket_platform.literature.residue_candidates import discover_residue_candidates
from pocket_platform.schemas.literature import PaperRelevance, StructuredArticle

RESIDUE_TOKEN_PATTERN = re.compile(
    r"\b(?:Ala|Arg|Asn|Asp|Cys|Gln|Glu|Gly|His|Ile|Leu|Lys|Met|Phe|Pro|Ser|Thr|Trp|Tyr|Val)"
    r"\s*\d+[A-Za-z]?\b",
    re.IGNORECASE,
)


def build_extraction_prompt(
    *,
    requested_target: str,
    article: StructuredArticle,
    relevance: PaperRelevance,
    article_text: str,
) -> str:
    """Build a prompt for explicit literature pocket and residue extraction."""

    relevance_json = relevance.model_dump_json()
    relevance_evidence = _relevance_evidence_text(relevance)
    relevance_residue_tokens = _relevance_residue_token_text(relevance)
    candidate_inventory = _candidate_inventory_text(article)
    return f"""Extract explicitly stated literature binding pockets and residue
mentions from this cleaned scientific article.

Requested target:
- target_name: {requested_target}

Article metadata:
- paper_id: {article.metadata.paper_id}
- title: {article.metadata.title or "unknown"}

Validated paper relevance:
- is_relevant: {relevance.is_relevant}
- target_matches: {relevance.target_matches}
- contains_residue_level_binding_evidence: {relevance.contains_residue_level_binding_evidence}

Validated relevance evidence spans:
{relevance_evidence}

Residue notation already present in relevance evidence or reason:
{relevance_residue_tokens}

Deterministic residue-like candidate inventory:
{candidate_inventory}

Rules:
- Extract only explicit statements from the cleaned article.
- If contains_residue_level_binding_evidence is true, the extraction must
  include at least one pocket and at least one residue mention supported by
  the validated relevance evidence or by another exact article span.
- Do not infer known motifs or missing residues.
- Do not assign a chain ID unless it is explicitly stated in the article.
- Do not merge separate pockets in this stage.
- Preserve comparison-protein residue mentions for later target attribution.
- Preserve ligand atom notation as text, but do not convert it into protein residues.
- Do not treat His-tags, P21, C-3, C-4', N-1, references, or figure numbers as protein residues.
- Do not use PDB coordinates, Fpocket output, or structural analysis.
- Do not perform residue-level target attribution yet.
- When a retained protein residue corresponds to a deterministic candidate,
  use that candidate_id as the mention_id and copy the candidate's source
  notation and evidence text exactly.
- Candidate types expression_tag_candidate, crystallographic_notation_candidate,
  ligand_atom_candidate, and ambiguous_candidate are not accepted protein
  residues.

The locked schema has no separate fields for pocket type or ligand names.
Preserve explicitly stated pocket type and ligand names in the pocket
description and evidence text.

Return only strict JSON matching LiteratureExtractionResult:
{{
  "article_id": "{article.metadata.paper_id}",
  "relevance": {relevance_json},
  "pockets": [
    {{
      "pocket_id": "stable id",
      "name": "pocket name",
      "description": "include explicitly stated pocket type and ligands here",
      "evidence": [
        {{
          "text": "exact supporting text span",
          "source_id": "section id",
          "section_title": "section title",
          "start_char": null,
          "end_char": null
        }}
      ],
      "residue_mentions": [
        {{
          "mention_id": "stable id",
          "residue": {{
            "residue_name": "LYS",
            "residue_number": 85,
            "chain_id": null,
            "insertion_code": null,
            "is_standard_amino_acid": true,
            "non_standard_label": null
          }},
          "source_notation": "Lys85",
          "attributed_target": "stated protein or unknown",
          "confidence": 0.0,
          "evidence": {{
            "text": "exact supporting text span",
            "source_id": "section id",
            "section_title": "section title",
            "start_char": null,
            "end_char": null
          }},
          "pocket_name": "pocket name"
        }}
      ],
      "information_type": "literature_supported"
    }}
  ],
  "rejected_mentions": [
    {{
      "mention_id": "stable id",
      "source_notation": "His6",
      "normalized_residue": null,
      "evidence": {{
        "text": "exact text span explaining rejection",
        "source_id": "section id",
        "section_title": "section title",
        "start_char": null,
        "end_char": null
      }},
      "reason": "expression_tag_artifact",
      "attributed_target": null
    }}
  ]
}}

Accepted residue mentions require exact evidence spans.
If the validated relevance evidence names residues such as Lys85, Asp133,
Val135, Asn64, Ser261, or Gly262, extract those residue mentions when the
article span explicitly links them to the requested target's small-molecule
binding site.
Do not return an article summary. Do not return top-level fields such as
title, abstract, sections, section, figures, tables, content, or paper_id.
The only allowed top-level fields are article_id, relevance, pockets, and
rejected_mentions.

Cleaned article text:
{article_text}"""


def build_extraction_repair_prompt(
    *,
    requested_target: str,
    article: StructuredArticle,
    invalid_response: str,
    validation_error: str,
    response_schema: dict[str, object] | None = None,
) -> str:
    """Build a schema-repair prompt for extraction JSON only."""

    schema = json.dumps(response_schema or {}, indent=2, sort_keys=True)
    relevance_evidence = _article_relevance_hint(article)
    return f"""Repair the previous literature extraction response so it is
strict JSON matching LiteratureExtractionResult.

Requested target: {requested_target}
Article paper_id: {article.metadata.paper_id}

Validation errors:
{validation_error}

Required LiteratureExtractionResult JSON schema:
{schema}

Article evidence hints:
{relevance_evidence}

Previous invalid response:
{invalid_response}

Return only the corrected JSON object with exactly these top-level fields:
article_id, relevance, pockets, rejected_mentions.

Do not return an article summary. Remove top-level fields such as title,
abstract, sections, section, figures, tables, content, and paper_id.
article_id must exactly equal: {article.metadata.paper_id}.
relevance must exactly equal the validated PaperRelevance object required by
the schema.

If the validation error says the residue-level relevant article requires at
least one extracted residue mention, create at least one pocket and residue
mention from exact article text that explicitly names a protein residue in a
small-molecule binding-site context. Do not return empty pockets for a
residue-level relevant article.

Do not add inferred residues. Do not perform residue-level target attribution."""


def _relevance_evidence_text(relevance: PaperRelevance) -> str:
    if not relevance.evidence:
        return "- none"
    return "\n".join(
        f"- [{item.source_id}] {item.section_title or 'unknown'}: {item.text}"
        for item in relevance.evidence
    )


def _relevance_residue_token_text(relevance: PaperRelevance) -> str:
    text = " ".join([item.text for item in relevance.evidence] + [relevance.reason or ""])
    tokens = sorted(
        {match.group(0).replace(" ", "") for match in RESIDUE_TOKEN_PATTERN.finditer(text)}
    )
    if not tokens:
        return "- none"
    return "\n".join(f"- {token}" for token in tokens)


def _article_relevance_hint(article: StructuredArticle) -> str:
    lines: list[str] = []
    for section in article.sections:
        residue_lines = [
            line.strip()
            for line in section.text.splitlines()
            if RESIDUE_TOKEN_PATTERN.search(line)
        ]
        for line in residue_lines:
            lines.append(f"- [{section.section_id}] {section.title}: {line}")
    return "\n".join(lines) if lines else "- none"


def _candidate_inventory_text(article: StructuredArticle) -> str:
    candidates = discover_residue_candidates(article)
    if not candidates:
        return "- none"
    lines: list[str] = []
    for candidate in candidates[:80]:
        lines.append(
            "- "
            f"{candidate.candidate_id}: {candidate.candidate_type}; "
            f"source_notation={candidate.source_notation}; "
            f"section={candidate.evidence.source_id}; "
            f"evidence={candidate.evidence.text}"
        )
    if len(candidates) > 80:
        lines.append(f"- ... {len(candidates) - 80} additional candidates omitted")
    return "\n".join(lines)
