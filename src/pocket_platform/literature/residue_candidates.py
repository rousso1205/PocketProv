"""Deterministic residue-like candidate discovery from structured articles."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import ExtractedResidueMention, StructuredArticle

CandidateType = Literal[
    "protein_residue_candidate",
    "expression_tag_candidate",
    "crystallographic_notation_candidate",
    "ligand_atom_candidate",
    "ambiguous_candidate",
]

STANDARD_RESIDUE_NAMES = {
    "ALA": "ALA",
    "ARG": "ARG",
    "ASN": "ASN",
    "ASP": "ASP",
    "CYS": "CYS",
    "GLN": "GLN",
    "GLU": "GLU",
    "GLY": "GLY",
    "HIS": "HIS",
    "ILE": "ILE",
    "LEU": "LEU",
    "LYS": "LYS",
    "MET": "MET",
    "PHE": "PHE",
    "PRO": "PRO",
    "SER": "SER",
    "THR": "THR",
    "TRP": "TRP",
    "TYR": "TYR",
    "VAL": "VAL",
}
RESIDUE_PATTERN = re.compile(
    r"\b(?:(?P<chain>[A-Za-z0-9]):)?"
    r"(?P<name>Ala|Arg|Asn|Asp|Cys|Gln|Glu|Gly|His|Ile|Leu|Lys|Met|Phe|Pro|Ser|Thr|Trp|Tyr|Val)"
    r"\s*(?P<number>\d+)(?P<insertion_code>[A-Za-z]?)\b",
    re.IGNORECASE,
)
EXPRESSION_TAG_PATTERN = re.compile(
    r"\b(?:His[-\s]?6|6xHis|polyhistidine|His[-\s]?tag)\b",
    re.IGNORECASE,
)
SPACE_GROUP_PATTERN = re.compile(r"\bP\s*2\s*1\b", re.IGNORECASE)
LIGAND_ATOM_PATTERN = re.compile(r"(?<![A-Za-z0-9])(?:C|N|O|S)-?\d+'?(?![A-Za-z0-9])")
BINDING_CONTEXT_PATTERN = re.compile(
    r"\b(bind|binding|bound|pocket|site|inhibitor|interaction|interact|contact|"
    r"hydrogen bond|hydrophobic|polar|ionic|morin|ligand)\b",
    re.IGNORECASE,
)
FIGURE_TABLE_PATTERN = re.compile(r"\b(?:Fig|Figure|Table)\.?\s*\d+[A-Za-z]?\b", re.IGNORECASE)
PDB_ID_PATTERN = re.compile(r"\b[0-9][A-Za-z0-9]{3}\b")
RESOLUTION_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\s*(?:A|Å|angstrom)\b", re.IGNORECASE)
ABBREVIATION_PLACEHOLDERS = {
    "Fig.": "Fig<DOT>",
    "Figs.": "Figs<DOT>",
    "Eq.": "Eq<DOT>",
    "e.g.": "e<DOT>g<DOT>",
    "i.e.": "i<DOT>e<DOT>",
}


class ResidueCandidate(BaseModel):
    """Application-owned residue-like candidate found before LLM extraction."""

    candidate_id: str
    candidate_type: CandidateType
    source_notation: str
    evidence: EvidenceSpan
    rule: str = Field(min_length=1)
    residue: ResidueIdentity | None = None


def discover_residue_candidates(article: StructuredArticle) -> list[ResidueCandidate]:
    """Return deterministic residue-like candidates in article order."""

    discovered: list[ResidueCandidate] = []
    seen: set[tuple[str, str, str, str]] = set()
    for section in article.sections:
        for clause in iter_residue_candidate_clauses(section.text):
            evidence = EvidenceSpan(
                text=clause,
                source_id=section.section_id,
                section_title=section.title,
            )
            for candidate_type, notation, residue, rule in _candidates_from_clause(clause):
                key = (candidate_type, notation, section.section_id, clause)
                if key in seen:
                    continue
                seen.add(key)
                discovered.append(
                    ResidueCandidate(
                        candidate_id=f"candidate-{len(discovered) + 1:04d}",
                        candidate_type=candidate_type,
                        source_notation=notation,
                        residue=residue,
                        evidence=evidence,
                        rule=rule,
                    )
                )
    return discovered


def protein_residue_candidates(article: StructuredArticle) -> list[ResidueCandidate]:
    """Return deterministic protein residue candidates only."""

    return [
        candidate
        for candidate in discover_residue_candidates(article)
        if candidate.candidate_type == "protein_residue_candidate"
    ]


def candidate_to_mention(
    candidate: ResidueCandidate,
    *,
    pocket_name: str = "literature-supported binding site",
    attributed_target: str = "unknown",
    confidence: float = 0.5,
) -> ExtractedResidueMention:
    """Convert a deterministic protein candidate into an extracted mention."""

    if candidate.residue is None:
        raise ValueError("protein residue candidate is required")
    return ExtractedResidueMention(
        mention_id=candidate.candidate_id,
        residue=candidate.residue,
        source_notation=candidate.source_notation,
        attributed_target=attributed_target,
        confidence=confidence,
        evidence=candidate.evidence,
        pocket_name=pocket_name,
    )


def iter_residue_candidate_clauses(text: str) -> list[str]:
    """Split text into audit clauses while preserving common figure abbreviations."""

    protected = text
    for original, replacement in ABBREVIATION_PLACEHOLDERS.items():
        protected = protected.replace(original, replacement)
    clauses = [
        _restore_placeholders(match.group(0).strip())
        for match in re.finditer(r".+?(?:[.!?](?=\s|$)|$)", protected, re.DOTALL)
        if match.group(0).strip()
    ]
    return [
        clause
        for clause in clauses
        if _contains_candidate_token(clause) and _contains_candidate_context(clause)
    ]


def _restore_placeholders(value: str) -> str:
    restored = value
    for original, replacement in ABBREVIATION_PLACEHOLDERS.items():
        restored = restored.replace(replacement, original)
    return " ".join(restored.split())


def _contains_candidate_token(clause: str) -> bool:
    return bool(
        RESIDUE_PATTERN.search(clause)
        or EXPRESSION_TAG_PATTERN.search(clause)
        or SPACE_GROUP_PATTERN.search(clause)
        or LIGAND_ATOM_PATTERN.search(clause)
    )


def _contains_candidate_context(clause: str) -> bool:
    return bool(BINDING_CONTEXT_PATTERN.search(clause) or EXPRESSION_TAG_PATTERN.search(clause))


def _candidates_from_clause(
    clause: str,
) -> list[tuple[CandidateType, str, ResidueIdentity | None, str]]:
    candidates: list[tuple[CandidateType, str, ResidueIdentity | None, str]] = []
    tag_spans = [match.span() for match in EXPRESSION_TAG_PATTERN.finditer(clause)]
    for match in EXPRESSION_TAG_PATTERN.finditer(clause):
        candidates.append(
            ("expression_tag_candidate", match.group(0).replace(" ", ""), None, "expression_tag")
        )
    for match in SPACE_GROUP_PATTERN.finditer(clause):
        candidates.append(
            (
                "crystallographic_notation_candidate",
                match.group(0).replace(" ", ""),
                None,
                "space_group",
            )
        )
    for match in LIGAND_ATOM_PATTERN.finditer(clause):
        candidates.append(("ligand_atom_candidate", match.group(0), None, "ligand_atom_label"))
    for match in RESIDUE_PATTERN.finditer(clause):
        if _span_inside_any(match.span(), tag_spans):
            continue
        residue_name = match.group("name").upper()
        insertion_code = match.group("insertion_code") or None
        source_notation = (
            f"{match.group('chain')}:" if match.group("chain") else ""
        ) + f"{match.group('name')}{match.group('number')}{insertion_code or ''}"
        candidates.append(
            (
                "protein_residue_candidate",
                source_notation,
                ResidueIdentity(
                    residue_name=STANDARD_RESIDUE_NAMES[residue_name],
                    residue_number=int(match.group("number")),
                    chain_id=match.group("chain"),
                    insertion_code=insertion_code,
                ),
                "standard_three_letter_residue",
            )
        )
    for pattern, rule in (
        (FIGURE_TABLE_PATTERN, "figure_or_table_reference"),
        (PDB_ID_PATTERN, "pdb_identifier"),
        (RESOLUTION_PATTERN, "resolution_or_distance_notation"),
    ):
        for match in pattern.finditer(clause):
            candidates.append(("ambiguous_candidate", match.group(0), None, rule))
    return candidates


def _span_inside_any(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    return any(start <= span[0] and span[1] <= end for start, end in spans)
