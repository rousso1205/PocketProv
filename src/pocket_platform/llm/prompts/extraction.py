"""Target-independent prompt contract for literature pocket extraction."""

from __future__ import annotations

from pocket_platform.schemas.literature import PaperRelevance, StructuredArticle


def build_extraction_prompt(
    *,
    requested_target: str,
    article: StructuredArticle,
    relevance: PaperRelevance,
    article_text: str,
) -> str:
    """Build a prompt for explicit literature pocket and residue extraction."""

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

Rules:
- Extract only explicit statements from the cleaned article.
- Do not infer known motifs or missing residues.
- Do not assign a chain ID unless it is explicitly stated in the article.
- Do not merge separate pockets in this stage.
- Preserve comparison-protein residue mentions for later target attribution.
- Preserve ligand atom notation as text, but do not convert it into protein residues.
- Do not treat His-tags, P21, C-3, C-4', N-1, references, or figure numbers as protein residues.
- Do not use PDB coordinates, Fpocket output, or structural analysis.
- Do not perform residue-level target attribution yet.

The locked schema has no separate fields for pocket type or ligand names.
Preserve explicitly stated pocket type and ligand names in the pocket
description and evidence text.

Return only strict JSON matching LiteratureExtractionResult:
{{
  "article_id": "{article.metadata.paper_id}",
  "relevance": <the validated PaperRelevance JSON object>,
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

Cleaned article text:
{article_text}"""


def build_extraction_repair_prompt(
    *,
    requested_target: str,
    article: StructuredArticle,
    invalid_response: str,
    validation_error: str,
) -> str:
    """Build a schema-repair prompt for extraction JSON only."""

    return f"""Repair the previous literature extraction response so it is
strict JSON matching LiteratureExtractionResult.

Requested target: {requested_target}
Article paper_id: {article.metadata.paper_id}

Validation problem:
{validation_error}

Previous invalid response:
{invalid_response}

Return only the corrected JSON object. Do not add inferred residues. Do not
perform residue-level target attribution."""
