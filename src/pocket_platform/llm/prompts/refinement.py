"""Prompt contract for literature pocket refinement."""

from __future__ import annotations

from pocket_platform.schemas.literature import LiteratureExtractionResult, StructuredArticle


def build_refinement_prompt(
    *,
    requested_target: str,
    article: StructuredArticle,
    extraction: LiteratureExtractionResult,
    accepted_count: int,
    rejected_count: int,
    article_text: str,
) -> str:
    """Build a prompt for literature-only pocket refinement."""

    return f"""Refine literature-defined binding pockets using only explicit
statements from the cleaned article and previous accepted/rejected mentions.

Requested target: {requested_target}
Article paper_id: {article.metadata.paper_id}
Initial pocket count: {len(extraction.pockets)}
Previously accepted residue mention count: {accepted_count}
Previously rejected residue mention count: {rejected_count}

Allowed changes:
- remove unsupported residues;
- add residues explicitly stated in the article but missed initially;
- merge duplicate descriptions of the same literature-defined pocket;
- split clearly distinct pockets that were incorrectly combined;
- reject PPI-only sites, DNA/RNA-binding sites, unrelated catalytic regions,
  and comparison-protein pockets.

Required preservation:
- exact evidence for every accepted residue;
- source section;
- source notation;
- chain only when explicitly stated;
- all previous rejected artifacts and comparison-protein residues.

Do not add residues from model knowledge. Do not use PDB coordinates, Fpocket
output, pocket matching, or structural analysis. Do not silently alter target
attribution decisions.

Return only strict JSON:
{{
  "refinement": <LiteratureRefinementResult JSON object>,
  "change_log": [
    {{
      "change_type": "residue_added",
      "description": "brief explanation",
      "related_id": "mention or pocket id"
    }}
  ]
}}

Allowed change_type values are:
residue_added, residue_removed, duplicate_pocket_merged, pocket_split,
pocket_rejected.

Cleaned article text:
{article_text}"""


def build_refinement_repair_prompt(
    *,
    requested_target: str,
    article: StructuredArticle,
    invalid_response: str,
    validation_error: str,
) -> str:
    """Build a schema-repair prompt for refinement output."""

    return f"""Repair the previous pocket-refinement response so it is strict JSON.

Requested target: {requested_target}
Article paper_id: {article.metadata.paper_id}

Validation problem:
{validation_error}

Previous invalid response:
{invalid_response}

Return only a JSON object with keys "refinement" and "change_log". Do not add
residues from model knowledge and do not alter target attribution decisions."""
