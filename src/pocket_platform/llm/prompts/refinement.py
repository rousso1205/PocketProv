"""Prompt contract for literature pocket refinement."""

from __future__ import annotations

import json

from pocket_platform.schemas.literature import LiteratureExtractionResult, StructuredArticle


def build_refinement_prompt(
    *,
    requested_target: str,
    article: StructuredArticle,
    extraction: LiteratureExtractionResult,
    accepted_count: int,
    rejected_count: int,
    article_text: str,
    response_schema: dict[str, object] | None = None,
) -> str:
    """Build a prompt for literature-only pocket refinement."""

    schema = json.dumps(response_schema or {}, indent=2, sort_keys=True)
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
- chain only when explicitly stated.

Rejected mentions are immutable application-owned audit records. Do not return
rejected_mentions, do not rename rejected mention IDs, and do not rewrite
rejection reasons, evidence, source sections, or target attribution. Application
code will copy all previous rejected mentions verbatim into the final audit
result.

Accepted residue identity and provenance are also application-owned. Use
existing accepted mention IDs for residue selection and pocket grouping. Do not
invent accepted mention IDs, source notation, residue names, residue numbers,
section IDs, or evidence text. Free-form values such as PDB, residue, binding
site, or unknown are invalid source_notation values for accepted residues.

Do not add residues from model knowledge. Do not use PDB coordinates, Fpocket
output, pocket matching, or structural analysis. Do not silently alter target
attribution decisions.

Return only strict JSON:
{{
  "refinement": <RefinementDraft JSON object without rejected_mentions>,
  "change_log": [
    {{
      "change_type": "residue_added",
      "description": "brief explanation",
      "related_id": "mention or pocket id"
    }}
  ]
}}

Required RefinementPayload JSON schema:
{schema}

The only allowed top-level fields are refinement and change_log.
Do not add wrapper fields such as response_type, fields, title, paper_id,
section, content, abstract, figures, or sections.

Inside refinement:
- article_id must exactly equal: {article.metadata.paper_id}
- requested_target must exactly equal: {requested_target}
- target_aliases must exactly match the configured target_aliases list in the
  schema.
- include accepted_mentions and literature_pockets only;
- do not include rejected_mentions.

Accepted mentions must not reference any previously rejected mention or
candidate ID. Accepted mention IDs should come from the previously accepted
candidate-backed mentions. Application code will reconstruct final accepted
mentions from those IDs.

Every change_log item must use fields change_type, description, and optional
related_id. Do not use log_entry.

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
    response_schema: dict[str, object] | None = None,
) -> str:
    """Build a schema-repair prompt for refinement output."""

    schema = json.dumps(response_schema or {}, indent=2, sort_keys=True)
    return f"""Repair the previous pocket-refinement response so it is strict JSON.

Requested target: {requested_target}
Article paper_id: {article.metadata.paper_id}

Validation errors:
{validation_error}

Required RefinementPayload JSON schema:
{schema}

Previous invalid response:
{invalid_response}

Return only a JSON object with keys "refinement" and "change_log".
Remove wrapper fields such as response_type, fields, title, paper_id, section,
content, abstract, figures, and sections.

Inside refinement, include article_id, requested_target, target_aliases,
accepted_mentions, and literature_pockets. Do not include rejected_mentions.
article_id must exactly equal: {article.metadata.paper_id}.
requested_target must exactly equal: {requested_target}.
target_aliases must exactly match the schema.

Rejected mentions are immutable application-owned audit records. The corrected
response must not delete, rename, rewrite, merge, deduplicate, or otherwise
alter them. Application code will restore them verbatim after this response is
validated.

Every change_log item must use fields change_type, description, and optional
related_id. Convert log_entry-style items into that shape.

Do not add residues from model knowledge and do not alter target attribution
decisions. Do not accept a mention using an ID that was previously rejected.
Do not repair accepted residue provenance by inventing source notation,
section IDs, or evidence text; use existing accepted mention IDs only."""
