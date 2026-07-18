"""Prompt contract for ambiguous clause-level target attribution."""

from __future__ import annotations


def build_target_attribution_prompt(
    *,
    requested_target: str,
    target_aliases: list[str],
    source_notation: str,
    supporting_clause: str,
) -> str:
    """Build a minimal verification prompt for one ambiguous residue mention."""

    aliases = ", ".join(target_aliases) if target_aliases else "none"
    return f"""Determine whether this single residue mention belongs to the
requested target protein.

Requested target: {requested_target}
Target aliases: {aliases}
Residue mention: {source_notation}
Supporting clause:
{supporting_clause}

Return only strict JSON:
{{
  "attributed_target": "target name or null",
  "matches_requested_target": true,
  "confidence": 0.0,
  "reason": "brief reason"
}}

Do not use document-level assumptions. Use only this clause."""
