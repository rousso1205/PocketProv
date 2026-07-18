"""Deterministic filtering of residue-like literature mentions."""

from __future__ import annotations

import re
from dataclasses import dataclass

from pocket_platform.schemas.literature import (
    ExtractedResidueMention,
    LiteratureExtractionResult,
    RejectedResidueMention,
)

STANDARD_AMINO_ACIDS = {
    "ALA",
    "ARG",
    "ASN",
    "ASP",
    "CYS",
    "GLN",
    "GLU",
    "GLY",
    "HIS",
    "ILE",
    "LEU",
    "LYS",
    "MET",
    "PHE",
    "PRO",
    "SER",
    "THR",
    "TRP",
    "TYR",
    "VAL",
}

ONE_LETTER_CODES = set("ARNDCQEGHILKMFPSTWYV")
BINDING_CONTEXT_RE = re.compile(
    r"\b(bind|binding|bound|pocket|site|ligand|inhibitor|contact)",
    re.I,
)


@dataclass(frozen=True)
class ResidueFilterResult:
    """Filtered residue mentions with explicit rejection records."""

    retained_mentions: list[ExtractedResidueMention]
    rejected_mentions: list[RejectedResidueMention]


def filter_extracted_residues(extraction: LiteratureExtractionResult) -> ResidueFilterResult:
    """Filter residue-like artifacts without target attribution or structure use."""

    retained: list[ExtractedResidueMention] = []
    rejected: list[RejectedResidueMention] = list(extraction.rejected_mentions)
    for mention in _iter_mentions(extraction):
        reason = rejection_reason_for_mention(mention)
        if reason:
            rejected.append(
                RejectedResidueMention(
                    mention_id=f"rejected-{mention.mention_id}",
                    source_notation=mention.source_notation,
                    normalized_residue=mention.residue,
                    evidence=mention.evidence,
                    reason=reason,
                    attributed_target=mention.attributed_target,
                )
            )
            continue
        retained.append(mention)
    return ResidueFilterResult(retained_mentions=retained, rejected_mentions=rejected)


def rejection_reason_for_mention(mention: ExtractedResidueMention) -> str | None:
    """Return a deterministic rejection reason for residue-like artifacts."""

    notation = mention.source_notation.strip()
    evidence_text = mention.evidence.text
    normalized_notation = notation.upper()
    residue_name = mention.residue.residue_name.upper()

    if _is_histidine_tag(notation, evidence_text):
        return "expression_tag_artifact"
    if _is_space_group(notation, evidence_text):
        return "crystallographic_space_group"
    if _is_ligand_atom_position(notation):
        return "ligand_atom_position"
    if _is_figure_or_table_number(notation, evidence_text):
        return "figure_or_table_number"
    if _is_citation_or_journal_volume(notation, evidence_text):
        return "citation_or_journal_volume"
    if residue_name not in STANDARD_AMINO_ACIDS and mention.residue.is_standard_amino_acid:
        return "malformed_amino_acid_name"
    if _is_unsupported_one_letter_notation(normalized_notation, evidence_text):
        return "unsupported_one_letter_residue_without_binding_context"
    return None


def _iter_mentions(
    extraction: LiteratureExtractionResult,
) -> list[ExtractedResidueMention]:
    return [
        mention
        for pocket in extraction.pockets
        for mention in pocket.residue_mentions
    ]


def _is_histidine_tag(notation: str, evidence_text: str) -> bool:
    combined = f"{notation} {evidence_text}".casefold()
    return bool(re.search(r"\b(his[-\s]?6|6xhis|polyhistidine|his[-\s]?tag)\b", combined))


def _is_space_group(notation: str, evidence_text: str) -> bool:
    combined = f"{notation} {evidence_text}".casefold()
    return bool(re.search(r"\bspace group\s+p\s*2\s*1\b|\bp\s*2\s*1\s+space group\b", combined))


def _is_ligand_atom_position(notation: str) -> bool:
    return bool(re.fullmatch(r"[CNOSPFIBRCL]{1,2}-?\d+'?", notation.upper()))


def _is_figure_or_table_number(notation: str, evidence_text: str) -> bool:
    escaped = re.escape(notation)
    return bool(re.search(rf"\b(fig(?:ure)?|table)\s+{escaped}\b", evidence_text, re.I))


def _is_citation_or_journal_volume(notation: str, evidence_text: str) -> bool:
    escaped = re.escape(notation)
    return bool(
        re.search(
            rf"\b(vol(?:ume)?|journal|citation|reference|acta|crystallogr)\s+{escaped}\b",
            evidence_text,
            re.I,
        )
        or re.search(rf"\b{escaped}\s*\(\d{{4}}\)", evidence_text)
    )


def _is_unsupported_one_letter_notation(
    normalized_notation: str,
    evidence_text: str,
) -> bool:
    match = re.fullmatch(r"([A-Z])\d{1,5}[A-Z]?", normalized_notation)
    if not match:
        return False
    return match.group(1) in ONE_LETTER_CODES and not BINDING_CONTEXT_RE.search(evidence_text)
