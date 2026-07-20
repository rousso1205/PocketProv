from __future__ import annotations

import re

from binding_pocket.models import RejectedResidue, ResidueExtractionResult, ResidueMention


THREE_TO_THREE = {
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

ONE_TO_THREE = {
    "A": "ALA",
    "R": "ARG",
    "N": "ASN",
    "D": "ASP",
    "C": "CYS",
    "Q": "GLN",
    "E": "GLU",
    "G": "GLY",
    "H": "HIS",
    "I": "ILE",
    "L": "LEU",
    "K": "LYS",
    "M": "MET",
    "F": "PHE",
    "P": "PRO",
    "S": "SER",
    "T": "THR",
    "W": "TRP",
    "Y": "TYR",
    "V": "VAL",
}

THREE_LETTER_PATTERN = re.compile(
    r"\b(?:(?:chain|Chain)\s+(?P<chain>[A-Za-z0-9])\s+)?"
    r"(?P<residue>ALA|ARG|ASN|ASP|CYS|GLN|GLU|GLY|HIS|ILE|LEU|LYS|MET|PHE|PRO|SER|THR|TRP|TYR|VAL|"
    r"Ala|Arg|Asn|Asp|Cys|Gln|Glu|Gly|His|Ile|Leu|Lys|Met|Phe|Pro|Ser|Thr|Trp|Tyr|Val)"
    r"[-\s]?(?P<number>\d{1,5})\b"
)

ONE_LETTER_PATTERN = re.compile(
    r"\b(?:(?:chain|Chain)\s+(?P<chain>[A-Za-z0-9])\s+)?"
    r"(?P<residue>[ARNDCQEGHILKMFPSTWYV])(?P<number>\d{1,5})\b"
)

BINDING_CONTEXT_WORDS = {
    "active",
    "atp",
    "bind",
    "binding",
    "contact",
    "hydrogen",
    "hydrophobic",
    "interact",
    "interaction",
    "inhibitor",
    "ligand",
    "pocket",
    "site",
}

REJECT_CONTEXT_WORDS = {
    "acta",
    "crystallogr",
    "figure",
    "space group",
}

TARGET_ALIASES = {
    "GSK3B": {"GSK3B", "GSK3Β", "GSK3BETA", "GSK-3B", "GSK-3Β", "GSK-3 BETA", "GSK3 BETA"},
    "GSK3β": {"GSK3B", "GSK3Β", "GSK3BETA", "GSK-3B", "GSK-3Β", "GSK-3 BETA", "GSK3 BETA"},
    "GSK3Î²": {"GSK3B", "GSK3Β", "GSK3BETA", "GSK-3B", "GSK-3Β", "GSK-3 BETA", "GSK3 BETA"},
}

KNOWN_COMPARISON_TARGETS = {"DAPK1", "CDK2", "ERK2", "P38", "JNK1"}


class RegexResidueExtractor:
    """Conservative fallback extractor for residue mentions in papers."""

    def extract(
        self,
        text: str,
        source: str,
        target: str | None = None,
    ) -> list[ResidueMention]:
        return self.extract_with_audit(text, source, target).retained_residues

    def extract_with_audit(
        self,
        text: str,
        source: str,
        target: str | None = None,
    ) -> ResidueExtractionResult:
        mentions: list[ResidueMention] = []
        rejected: list[RejectedResidue] = []
        seen: set[tuple[str | None, str, int, str]] = set()

        for match in _iter_residue_matches(text):
            raw = match.group("residue").upper()
            residue_name = THREE_TO_THREE.get(raw) or ONE_TO_THREE.get(raw)
            if residue_name is None:
                continue

            residue_number = int(match.group("number"))
            chain_id = match.group("chain")
            evidence = _window(text, match.start(), match.end())
            reject_evidence = _window(text, match.start(), match.end(), radius=28)
            source_notation = match.group(0)
            attributed_target, target_confidence = _attribute_target(text, match.start(), match.end(), target)

            rejection_reason = _rejection_reason(
                raw_residue=raw,
                evidence=evidence,
                reject_evidence=reject_evidence,
                attributed_target=attributed_target,
                requested_target=target,
            )
            if rejection_reason:
                rejected.append(
                    RejectedResidue(
                        source_notation=source_notation,
                        residue_name=residue_name,
                        residue_number=residue_number,
                        chain_id=chain_id,
                        source=source,
                        evidence=evidence,
                        attributed_target=attributed_target,
                        rejection_reason=rejection_reason,
                    )
                )
                continue

            key = (chain_id, residue_name, residue_number, source)
            if key in seen:
                continue
            seen.add(key)

            mentions.append(
                ResidueMention(
                    residue_name=residue_name,
                    residue_number=residue_number,
                    chain_id=chain_id,
                    source=source,
                    evidence=evidence,
                    source_notation=source_notation,
                    attributed_target=attributed_target,
                    target_attribution_confidence=target_confidence,
                )
            )

        return ResidueExtractionResult(
            retained_residues=mentions,
            rejected_residues=rejected,
        )


def _iter_residue_matches(text: str):
    yield from THREE_LETTER_PATTERN.finditer(text)
    yield from ONE_LETTER_PATTERN.finditer(text)


def _rejection_reason(
    raw_residue: str,
    evidence: str,
    reject_evidence: str,
    attributed_target: str | None,
    requested_target: str | None,
) -> bool:
    normalized = evidence.lower()
    reject_normalized = reject_evidence.lower()

    if any(word in reject_normalized for word in REJECT_CONTEXT_WORDS):
        return "crystallography_or_reference_context"

    if raw_residue == "HIS" and re.search(r"\bhis[-\s]?6\b", reject_normalized):
        return "expression_tag_artifact"

    has_binding_context = any(word in normalized for word in BINDING_CONTEXT_WORDS)
    if len(raw_residue) == 1 and not has_binding_context:
        return "one_letter_code_without_binding_context"

    if not has_binding_context:
        return "missing_binding_context"

    if requested_target and attributed_target:
        requested_aliases = _aliases_for_target(requested_target)
        if _normalize_target(attributed_target) not in requested_aliases:
            return f"attributed_to_comparison_protein:{attributed_target}"

    return None


def _attribute_target(
    text: str,
    start: int,
    end: int,
    requested_target: str | None,
) -> tuple[str | None, float]:
    clause = _clause_window(text, start, end)
    clause_targets = _targets_in_text(clause)
    if clause_targets:
        return clause_targets[0], 0.9

    wider = _window(text, start, end, radius=180)
    wider_targets = _targets_in_text(wider)
    if wider_targets:
        return wider_targets[0], 0.65

    if requested_target:
        return requested_target, 0.35

    return None, 0.0


def _targets_in_text(text: str) -> list[str]:
    normalized = _normalize_target(text)
    targets: list[str] = []
    for canonical, aliases in TARGET_ALIASES.items():
        if any(alias in normalized for alias in aliases):
            targets.append(canonical)
            break

    for target in KNOWN_COMPARISON_TARGETS:
        if target in normalized:
            targets.append(target)

    return targets


def _aliases_for_target(target: str) -> set[str]:
    normalized = _normalize_target(target)
    aliases = {normalized}
    aliases.update(TARGET_ALIASES.get(target, set()))
    aliases.update(TARGET_ALIASES.get(normalized, set()))
    return {_normalize_target(alias) for alias in aliases}


def _normalize_target(text: str) -> str:
    return (
        text.upper()
        .replace("β", "B")
        .replace("Β", "B")
        .replace("Î²", "B")
        .replace("-", "")
        .replace("_", "")
    )


def _clause_window(text: str, start: int, end: int) -> str:
    left_candidates = [text.rfind(mark, 0, start) for mark in ".;\n"]
    right_candidates = [text.find(mark, end) for mark in ".;\n"]
    left = max([candidate for candidate in left_candidates if candidate >= 0], default=max(0, start - 120))
    right = min([candidate for candidate in right_candidates if candidate >= 0], default=min(len(text), end + 120))
    return text[left + 1 : right]


def _window(text: str, start: int, end: int, radius: int = 80) -> str:
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    return " ".join(text[left:right].split())
