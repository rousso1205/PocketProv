"""Residue-level literature evidence export for publication case studies.

This layer consumes already cleaned case-study literature artifacts and creates
publication-facing raw evidence records. It does not rerun GROBID, call the LLM,
deduplicate residues, map residues to a structure, run Fpocket, rank pockets, or
use retrospective ligand information.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from pocket_platform.config import AppSettings
from pocket_platform.literature.residue_candidates import (
    RESIDUE_PATTERN,
    STANDARD_RESIDUE_NAMES,
    ResidueCandidate,
    discover_residue_candidates,
    iter_residue_candidate_clauses,
)
from pocket_platform.literature.target_attribution import ClauseTargetAttributor
from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import (
    ExtractedResidueMention,
    PaperMetadata,
    StructuredArticle,
    StructuredSection,
)
from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig

EvidenceType = Literal[
    "crystallographic_structural",
    "ligand_or_substrate_contact",
    "catalytic_or_functional",
    "mutagenesis",
    "regulatory_or_allosteric",
    "review_or_background",
    "computational_only",
    "uncertain",
]
EvidenceStatus = Literal["accepted", "rejected", "uncertain"]
ResidueOwner = Literal[
    "target_protein",
    "substrate_or_peptide",
    "ligand",
    "comparison_protein",
    "other_protein",
    "ambiguous",
    "unresolved",
]
TargetAttributionStatus = Literal[
    "target_attributed",
    "substrate_or_peptide",
    "comparison_protein",
    "other_protein",
    "ambiguous_target",
    "not_applicable",
]

METHOD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("X-ray crystallography", re.compile(r"\b(x-ray|crystal structure|crystallograph)", re.I)),
    ("cryo-EM", re.compile(r"\bcryo[-\s]?em\b", re.I)),
    ("mutagenesis", re.compile(r"\b(mutagenesis|mutant|mutation)\b", re.I)),
    ("enzyme kinetics", re.compile(r"\b(enzyme kinetics|kinetic assay|kinase assay)\b", re.I)),
    ("SPR", re.compile(r"\bSPR\b|surface plasmon resonance", re.I)),
    ("biochemical assay", re.compile(r"\bbiochemical assay\b", re.I)),
    ("cell-based assay", re.compile(r"\bcell[-\s]?based assay\b", re.I)),
    (
        "computational modeling",
        re.compile(r"\b(docking|molecular dynamics|in silico|modeling)\b", re.I),
    ),
)
EVIDENCE_TYPE_PATTERNS: tuple[tuple[EvidenceType, re.Pattern[str]], ...] = (
    (
        "computational_only",
        re.compile(r"\b(docking|molecular dynamics|in silico|modeling)\b", re.I),
    ),
    ("mutagenesis", re.compile(r"\b(mutagenesis|mutant|mutation)\b", re.I)),
    (
        "crystallographic_structural",
        re.compile(r"\b(x-ray|crystal structure|crystallograph|electron density)\b", re.I),
    ),
    (
        "catalytic_or_functional",
        re.compile(r"\b(catalytic|catalysis|activity|functional|enzyme kinetics)\b", re.I),
    ),
    (
        "regulatory_or_allosteric",
        re.compile(r"\b(regulatory|allosteric|activation loop|phosphorylation)\b", re.I),
    ),
    ("review_or_background", re.compile(r"\b(review|previously reported|background)\b", re.I)),
    (
        "ligand_or_substrate_contact",
        re.compile(
            r"\b(ligand|substrate|inhibitor|contact|interact|hydrogen bond|binding pocket)\b",
            re.I,
        ),
    ),
)
MALFORMED_RESIDUE_PATTERN = re.compile(
    r"\b(?P<name>Ala|Arg|Asn|Asp|Cys|Gln|Glu|Gly|His|Ile|Leu|Lys|Met|Phe|Pro|Ser|Thr|Trp|Tyr|Val)"
    r"\s*(?P<label>[A-Za-z?]{1,8})\b",
    re.I,
)
BINDING_OR_EVIDENCE_CONTEXT = re.compile(
    r"\b(bind|binding|bound|pocket|site|ligand|substrate|inhibitor|contact|interact|"
    r"catalytic|activity|mutagenesis|mutation|crystal|docking|allosteric|regulatory|"
    r"peptide|phosphor\w*|phosphoprimed)\b",
    re.I,
)
ONE_LETTER_RESIDUE_NAMES = {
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
ONE_LETTER_RESIDUE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])(?:(?P<chain>[A-Za-z0-9]):)?"
    r"(?P<letter>[ARNDCQEGHILKMFPSTWYV])"
    r"(?P<number>\d{1,4})(?P<insertion_code>[A-Za-z]?)(?![A-Za-z0-9])"
)
ONE_LETTER_RANGE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?P<start_letter>[ARNDCQEGHILKMFPSTWYV])(?P<start_number>\d{1,4})"
    r"\s*[-\u2010-\u2015]\s*"
    r"(?P<end_letter>[ARNDCQEGHILKMFPSTWYV])(?P<end_number>\d{1,4})"
    r"(?![A-Za-z0-9])"
)
ONE_LETTER_CONTEXT_PATTERN = re.compile(
    r"\b(active sites?|binding sites?|inhibitor binding|ligand binding|catalytic|"
    r"contact|hydrogen bond|flap)\b",
    re.I,
)
CSV_COLUMNS = [
    "evidence_id",
    "article_id",
    "filename",
    "section",
    "residue_raw",
    "residue_name",
    "residue_number",
    "target_attributed",
    "residue_owner",
    "residue_owner_confidence",
    "residue_owner_reason",
    "target_mapping_eligible",
    "evidence_type",
    "experimental_method",
    "confidence",
    "source_text",
    "status",
    "warnings",
]
ATTRIBUTION_AUDIT_COLUMNS = [
    "evidence_id",
    "article_id",
    "raw_residue_text",
    "normalized_residue",
    "source_text",
    "residue_owner",
    "residue_owner_confidence",
    "residue_owner_reason",
    "target_attribution_status",
    "target_mapping_eligible",
    "evidence_type",
    "warnings",
]

TARGET_BETA_VARIANTS = (
    "GSK3B",
    "GSK3 beta",
    "GSK3-beta",
    "GSK-3 beta",
    "GSK3\u2424",
    "GSK-3\u2424",
    "GSK3\u256c\u2593",
    "GSK-3\u256c\u2593",
    "GSK3β",
    "GSK-3β",
    "GSK3Β",
    "GSK-3Β",
    "GSK3Î²",
    "GSK-3Î²",
    "GSK3╬▓",
    "GSK-3╬▓",
)
SUBSTRATE_PATTERN_TEMPLATES = (
    r"\b(?:substrate|peptide)\s+(?:residue\s+)?{residue}\b",
    r"\b{residue}\s+(?:of|in|within)\s+(?:the\s+)?(?:substrate|peptide)\b",
    r"\b(?:substrate|peptide).{0,80}\b(?:phosphorylat|mutat|substitut).{0,80}\b{residue}\b",
    r"\b(?:phosphorylated|phosphoprimed)\s+at\s+{residue}\b",
)
NON_TARGET_OWNER_PATTERN = (
    r"\b{residue}\s+(?:of|in|within)\s+(?:human\s+)?(?P<owner>[A-Z][A-Za-z0-9-]{1,40}"
    r"(?:\s+[A-Z][A-Za-z0-9-]{1,40}){0,3})\b"
)
TARGET_PATTERN_TEMPLATES = (
    r"\b{residue}\s+(?:of|in|within)\s+{target}\b",
    r"\b{target}\s+(?:residue\s+)?{residue}\b",
    r"\b{target}\s+.{0,60}(?:binding|ATP|pocket|active site).{0,60}\b{residue}\b",
    r"\b{target}\b(?=[^.]{0,120}\b(?:binding|ATP|pocket|active site|contact|"
    r"interact|crystal structure|structure|catalytic|activity|mutagenesis|ligand|"
    r"inhibitor)\b).{0,140}\b{residue}\b",
    r"\b{residue}\b(?=[^.]{0,240}\b{target}\b)(?=[^.]{0,240}\b(?:binding|ATP|"
    r"pocket|active site|contact|interact|mutation|mutagenesis|reaction|substrate|"
    r"inhibitor|ligand|phosphoprimed)\b)",
)
COMPARISON_PREFIX_PATTERN = r"\b(?P<entity>[A-Z][A-Z0-9]{2,8})\s+{residue}\b"


class CaseStudyEvidenceExtractionError(RuntimeError):
    """Raised when publication evidence extraction cannot run technically."""


class CaseStudyEvidenceRecord(BaseModel):
    """One raw publication evidence record with article-level provenance."""

    evidence_id: str
    article_id: str
    source_filename: str
    article_title: str | None = None
    section_title: str
    source_text: str
    residue_raw: str
    residue_name: str | None = None
    residue_number: int | None = None
    target_name: str
    target_attribution_status: TargetAttributionStatus
    target_attributed: bool
    residue_owner: ResidueOwner = "unresolved"
    residue_owner_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    residue_owner_reason: str = "not_classified"
    target_mapping_eligible: bool = False
    chain_id: str | None = None
    evidence_type: EvidenceType
    experimental_method: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    status: EvidenceStatus
    warnings: list[str] = Field(default_factory=list)


class CaseStudyEvidenceSummary(BaseModel):
    """Aggregate publication evidence extraction counts."""

    target_id: str
    generated_at: str
    articles_available: int = Field(ge=0)
    articles_processed: int = Field(ge=0)
    articles_with_at_least_one_residue_record: int = Field(ge=0)
    total_residue_mentions: int = Field(ge=0)
    successfully_normalized_residue_mentions: int = Field(ge=0)
    rejected_or_uncertain_residue_mentions: int = Field(ge=0)
    target_attributed_evidence_records: int = Field(ge=0)
    evidence_counts_by_evidence_type: dict[str, int] = Field(default_factory=dict)
    evidence_counts_by_article: dict[str, int] = Field(default_factory=dict)
    article_qc_counts: dict[str, dict[str, int]] = Field(default_factory=dict)
    evidence_counts_by_experimental_method: dict[str, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class CaseStudyEvidenceRunResult(BaseModel):
    """Complete result from publication evidence extraction."""

    case_study_root: Path
    evidence_root: Path
    records: list[CaseStudyEvidenceRecord]
    summary: CaseStudyEvidenceSummary


class LiteratureArticleRecord(BaseModel):
    """Subset of literature ingestion metadata consumed by this layer."""

    article_id: str
    configured_path: str
    original_filename: str
    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    doi: str | None = None
    publication_year: int | None = None
    parse_status: str
    section_names: list[str] = Field(default_factory=list)
    cleaned_text_path: str | None = None

    @model_validator(mode="after")
    def _paths_are_relative(self) -> LiteratureArticleRecord:
        for value in (self.configured_path, self.cleaned_text_path):
            if value and _looks_absolute(value):
                raise ValueError("article metadata paths must be relative")
        return self


def run_case_study_evidence_extraction(
    *,
    config_path: Path,
    settings: AppSettings | None = None,
    generated_at: str | None = None,
    overwrite: bool = False,
) -> CaseStudyEvidenceRunResult:
    """Extract raw residue-level evidence from cleaned case-study literature."""

    config = _load_config(config_path)
    case_root = config_path.parent
    evidence_root = case_root / "evidence"
    _prepare_evidence_root(evidence_root, overwrite)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    resolved_settings = settings or AppSettings()
    articles = _load_literature_articles(case_root)
    records: list[CaseStudyEvidenceRecord] = []
    warnings: list[str] = []

    for article_index, article_record in enumerate(articles, start=1):
        if article_record.parse_status != "succeeded":
            warnings.append(f"article_not_successfully_parsed:{article_record.article_id}")
            continue
        if not article_record.cleaned_text_path:
            warnings.append(f"missing_cleaned_text_path:{article_record.article_id}")
            continue
        cleaned_path = case_root / article_record.cleaned_text_path
        if not cleaned_path.exists():
            warnings.append(f"cleaned_text_file_missing:{article_record.article_id}")
            continue
        article = _article_from_cleaned_text(
            article_record,
            cleaned_path.read_text(encoding="utf-8"),
        )
        article_records = _records_from_article(
            config=config,
            article=article,
            source_filename=article_record.original_filename,
            settings=resolved_settings,
            article_index=article_index,
        )
        records.extend(article_records)

    summary = _summary(config, records, articles, warnings, timestamp)
    _write_json(evidence_root / "literature_evidence.json", {"records": records})
    _write_csv(evidence_root / "literature_evidence.csv", records)
    _write_attribution_audit_csv(evidence_root / "residue_attribution_audit.csv", records)
    _write_json(evidence_root / "evidence_extraction_summary.json", summary)
    return CaseStudyEvidenceRunResult(
        case_study_root=case_root,
        evidence_root=evidence_root,
        records=records,
        summary=summary,
    )


def _records_from_article(
    *,
    config: PublicationCaseStudyConfig,
    article: StructuredArticle,
    source_filename: str,
    settings: AppSettings,
    article_index: int,
) -> list[CaseStudyEvidenceRecord]:
    attributor = ClauseTargetAttributor(
        requested_target=config.target_config.target_name,
        target_aliases=config.target_config.target_aliases,
        settings=settings.llm,
        llm_client=None,
    )
    candidates = [
        candidate
        for candidate in discover_residue_candidates(article)
        if candidate.candidate_type == "protein_residue_candidate"
    ]
    candidates.extend(
        _context_residue_candidates(
            article,
            existing=candidates,
            target_aliases=config.target_config.target_aliases,
        )
    )
    candidates.extend(_malformed_residue_candidates(article, start_index=len(candidates) + 1))
    records: list[CaseStudyEvidenceRecord] = []
    for candidate in candidates:
        evidence_id = f"evidence-{article_index:04d}-{len(records) + 1:04d}"
        records.append(
            _record_from_candidate(
                evidence_id=evidence_id,
                candidate=candidate,
                article=article,
                source_filename=source_filename,
                config=config,
                attributor=attributor,
            )
        )
    return records


def _record_from_candidate(
    *,
    evidence_id: str,
    candidate: ResidueCandidate,
    article: StructuredArticle,
    source_filename: str,
    config: PublicationCaseStudyConfig,
    attributor: ClauseTargetAttributor,
) -> CaseStudyEvidenceRecord:
    section_title = candidate.evidence.section_title or _section_title(article, candidate.evidence)
    evidence_type = _evidence_type(candidate.evidence.text, section_title)
    method = _experimental_method(candidate.evidence.text, section_title)
    warnings: list[str] = []

    if candidate.residue is None:
        warnings.append("residue_normalization_failed")
        return CaseStudyEvidenceRecord(
            evidence_id=evidence_id,
            article_id=article.metadata.paper_id,
            source_filename=source_filename,
            article_title=article.metadata.title,
            section_title=section_title,
            source_text=candidate.evidence.text,
            residue_raw=candidate.source_notation,
            residue_name=None,
            residue_number=None,
            target_name=config.target_config.target_name,
            target_attribution_status="not_applicable",
            target_attributed=False,
            residue_owner="unresolved",
            residue_owner_confidence=0.0,
            residue_owner_reason="residue_not_confidently_normalized",
            target_mapping_eligible=False,
            chain_id=None,
            evidence_type="uncertain" if evidence_type != "computational_only" else evidence_type,
            experimental_method=method,
            confidence=0.0,
            status="uncertain",
            warnings=warnings,
        )
    if candidate.residue.residue_number <= 0:
        warnings.append("non_positive_residue_number_rejected")
        return CaseStudyEvidenceRecord(
            evidence_id=evidence_id,
            article_id=article.metadata.paper_id,
            source_filename=source_filename,
            article_title=article.metadata.title,
            section_title=section_title,
            source_text=candidate.evidence.text,
            residue_raw=candidate.source_notation,
            residue_name=candidate.residue.residue_name,
            residue_number=candidate.residue.residue_number,
            target_name=config.target_config.target_name,
            target_attribution_status="not_applicable",
            target_attributed=False,
            residue_owner="unresolved",
            residue_owner_confidence=0.0,
            residue_owner_reason="non_positive_residue_number",
            target_mapping_eligible=False,
            chain_id=candidate.residue.chain_id,
            evidence_type="uncertain",
            experimental_method=method,
            confidence=0.0,
            status="rejected",
            warnings=warnings,
        )

    mention = ExtractedResidueMention(
        mention_id=candidate.candidate_id,
        residue=candidate.residue,
        source_notation=candidate.source_notation,
        attributed_target="unknown",
        confidence=0.5,
        evidence=candidate.evidence,
        pocket_name="publication case-study evidence",
    )
    decision = attributor.attribute_mention(mention)
    owner, owner_confidence, owner_reason = _classify_residue_owner(
        text=f"{article.metadata.title or ''}. {section_title}. {candidate.evidence.text}",
        residue_raw=candidate.source_notation,
        target_aliases=config.target_config.target_aliases,
        attributor_rejection_reason=decision.rejection_reason,
    )
    target_mapping_eligible = owner == "target_protein" and owner_confidence >= 0.8
    attribution_status = _attribution_status(
        rejection_reason=decision.rejection_reason,
        retain=target_mapping_eligible,
        owner=owner,
    )
    status: EvidenceStatus = "accepted" if target_mapping_eligible else "rejected"
    if not target_mapping_eligible:
        warnings.append(decision.rejection_reason or "target_attribution_rejected")
    if owner != "target_protein":
        warnings.append(f"residue_owner_{owner}")
    if candidate.rule == "case_study_one_letter_residue_context":
        warnings.append("one_letter_residue_notation_normalized")
    return CaseStudyEvidenceRecord(
        evidence_id=evidence_id,
        article_id=article.metadata.paper_id,
        source_filename=source_filename,
        article_title=article.metadata.title,
        section_title=section_title,
        source_text=candidate.evidence.text,
        residue_raw=candidate.source_notation,
        residue_name=candidate.residue.residue_name,
        residue_number=candidate.residue.residue_number,
        target_name=config.target_config.target_name,
        target_attribution_status=attribution_status,
        target_attributed=target_mapping_eligible,
        residue_owner=owner,
        residue_owner_confidence=owner_confidence,
        residue_owner_reason=owner_reason,
        target_mapping_eligible=target_mapping_eligible,
        chain_id=candidate.residue.chain_id,
        evidence_type=evidence_type,
        experimental_method=method,
        confidence=decision.confidence if target_mapping_eligible else 0.0,
        status=status,
        warnings=warnings,
    )


def _malformed_residue_candidates(
    article: StructuredArticle,
    *,
    start_index: int,
) -> list[ResidueCandidate]:
    candidates: list[ResidueCandidate] = []
    existing_clauses = {
        candidate.evidence.text
        for candidate in discover_residue_candidates(article)
        if candidate.candidate_type == "protein_residue_candidate"
    }
    for section in article.sections:
        for clause in _evidence_clauses(section.text):
            if clause in existing_clauses:
                continue
            for match in MALFORMED_RESIDUE_PATTERN.finditer(clause):
                source_notation = f"{match.group('name')}{match.group('label')}"
                if RESIDUE_PATTERN.fullmatch(source_notation):
                    continue
                candidates.append(
                    ResidueCandidate(
                        candidate_id=f"malformed-candidate-{start_index + len(candidates):04d}",
                        candidate_type="ambiguous_candidate",
                        source_notation=source_notation,
                        evidence=EvidenceSpan(
                            text=clause,
                            source_id=section.section_id,
                            section_title=section.title,
                        ),
                        rule="malformed_residue_notation",
                        residue=None,
                    )
                )
    return candidates


def _context_residue_candidates(
    article: StructuredArticle,
    *,
    existing: list[ResidueCandidate],
    target_aliases: list[str],
) -> list[ResidueCandidate]:
    candidates: list[ResidueCandidate] = []
    seen = {
        (candidate.source_notation, candidate.evidence.source_id, candidate.evidence.text)
        for candidate in existing
    }
    for section in article.sections:
        for clause in _evidence_clauses(section.text):
            if not BINDING_OR_EVIDENCE_CONTEXT.search(clause):
                continue
            for match in RESIDUE_PATTERN.finditer(clause):
                insertion_code = match.group("insertion_code") or None
                source_notation = (
                    f"{match.group('chain')}:" if match.group("chain") else ""
                ) + f"{match.group('name')}{match.group('number')}{insertion_code or ''}"
                key = (source_notation, section.section_id, clause)
                if key in seen:
                    continue
                seen.add(key)
                residue_name = match.group("name").upper()
                candidates.append(
                    ResidueCandidate(
                        candidate_id=(
                            f"context-candidate-{len(existing) + len(candidates) + 1:04d}"
                        ),
                        candidate_type="protein_residue_candidate",
                        source_notation=source_notation,
                        evidence=EvidenceSpan(
                            text=clause,
                            source_id=section.section_id,
                            section_title=section.title,
                        ),
                        rule="case_study_evidence_context_residue",
                        residue=ResidueIdentity(
                            residue_name=STANDARD_RESIDUE_NAMES[residue_name],
                            residue_number=int(match.group("number")),
                            chain_id=match.group("chain"),
                            insertion_code=insertion_code,
                        ),
                    )
                )
            candidates.extend(
                _one_letter_context_candidates(
                    clause=clause,
                    section=section,
                    existing_count=len(existing),
                    current_candidates=candidates,
                    seen=seen,
                    target_aliases=target_aliases,
                )
            )
    return candidates


def _one_letter_context_candidates(
    *,
    clause: str,
    section: StructuredSection,
    existing_count: int,
    current_candidates: list[ResidueCandidate],
    seen: set[tuple[str, str, str]],
    target_aliases: list[str],
) -> list[ResidueCandidate]:
    if not _one_letter_clause_is_target_context(clause, target_aliases):
        return []
    candidates: list[ResidueCandidate] = []
    for match in ONE_LETTER_RESIDUE_PATTERN.finditer(clause):
        source_notation = (
            f"{match.group('chain')}:" if match.group("chain") else ""
        ) + f"{match.group('letter')}{match.group('number')}{match.group('insertion_code') or ''}"
        if not _one_letter_candidate_is_likely_residue(clause, source_notation):
            continue
        key = (source_notation, section.section_id, clause)
        if key in seen:
            continue
        seen.add(key)
        residue_name = ONE_LETTER_RESIDUE_NAMES[match.group("letter").upper()]
        candidates.append(
            ResidueCandidate(
                candidate_id=(
                    "one-letter-candidate-"
                    f"{existing_count + len(current_candidates) + len(candidates) + 1:04d}"
                ),
                candidate_type="protein_residue_candidate",
                source_notation=source_notation,
                evidence=EvidenceSpan(
                    text=clause,
                    source_id=section.section_id,
                    section_title=section.title,
                ),
                rule="case_study_one_letter_residue_context",
                residue=ResidueIdentity(
                    residue_name=residue_name,
                    residue_number=int(match.group("number")),
                    chain_id=match.group("chain"),
                    insertion_code=match.group("insertion_code") or None,
                ),
            )
        )
    return candidates


def _one_letter_clause_is_target_context(clause: str, target_aliases: list[str]) -> bool:
    normalized_clause = _normalize_target_alias_text(clause)
    target_pattern = _target_alias_regex(target_aliases)
    return bool(
        ONE_LETTER_CONTEXT_PATTERN.search(normalized_clause)
        and re.search(target_pattern, normalized_clause, re.I)
        and (
            ONE_LETTER_RESIDUE_PATTERN.search(normalized_clause)
            or ONE_LETTER_RANGE_PATTERN.search(normalized_clause)
        )
    )


def _one_letter_candidate_is_likely_residue(clause: str, source_notation: str) -> bool:
    notation = re.escape(source_notation)
    return not bool(
        re.search(
            rf"\b(?:inhibitor|compound|ligand|structure|system|assay|instrument)\s+{notation}\b",
            clause,
            re.I,
        )
        or re.search(
            rf"\b{notation}\s+(?:system|assay|instrument|compound|inhibitor|ligand)\b",
            clause,
            re.I,
        )
    )


def _article_from_cleaned_text(
    record: LiteratureArticleRecord,
    cleaned_text: str,
) -> StructuredArticle:
    blocks = [block.strip() for block in cleaned_text.split("\n\n") if block.strip()]
    if blocks and record.title and blocks[0].strip() == record.title.strip():
        blocks = blocks[1:]
    sections: list[StructuredSection] = []
    for index, block in enumerate(blocks, start=1):
        lines = block.splitlines()
        title = lines[0].strip() if lines else f"Section {index}"
        text = "\n".join(line.strip() for line in lines[1:] if line.strip()).strip()
        if not text:
            continue
        sections.append(
            StructuredSection(
                section_id=_section_id(title, index),
                title=title,
                text=text,
                section_type="abstract" if title.casefold() == "abstract" else "body",
            )
        )
    return StructuredArticle(
        metadata=PaperMetadata(
            paper_id=record.article_id,
            title=record.title,
            doi=record.doi,
            authors=record.authors,
            year=record.publication_year,
        ),
        sections=sections,
        source_artifact_id=f"publication-case-study:{record.article_id}:cleaned_text",
    )


def _summary(
    config: PublicationCaseStudyConfig,
    records: list[CaseStudyEvidenceRecord],
    articles: list[LiteratureArticleRecord],
    warnings: list[str],
    generated_at: str,
) -> CaseStudyEvidenceSummary:
    processed_articles = {
        record.article_id for record in records
    } | {
        article.article_id
        for article in articles
        if article.parse_status == "succeeded" and article.cleaned_text_path
    }
    article_counts = Counter(record.article_id for record in records)
    type_counts = Counter(record.evidence_type for record in records)
    method_counts = Counter(
        record.experimental_method for record in records if record.experimental_method
    )
    rejected_or_uncertain = sum(1 for record in records if record.status != "accepted")
    return CaseStudyEvidenceSummary(
        target_id=config.case_study_id,
        generated_at=generated_at,
        articles_available=len(articles),
        articles_processed=len(processed_articles),
        articles_with_at_least_one_residue_record=len(article_counts),
        total_residue_mentions=len(records),
        successfully_normalized_residue_mentions=sum(
            1 for record in records if record.residue_name and record.residue_number is not None
        ),
        rejected_or_uncertain_residue_mentions=rejected_or_uncertain,
        target_attributed_evidence_records=sum(1 for record in records if record.target_attributed),
        evidence_counts_by_evidence_type=dict(sorted(type_counts.items())),
        evidence_counts_by_article=dict(sorted(article_counts.items())),
        article_qc_counts=_article_qc_counts(records, articles),
        evidence_counts_by_experimental_method=dict(sorted(method_counts.items())),
        warnings=warnings,
    )


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        msg = f"could not load case-study config: {path}"
        raise CaseStudyEvidenceExtractionError(msg) from error


def _load_literature_articles(case_root: Path) -> list[LiteratureArticleRecord]:
    path = case_root / "literature" / "literature_articles.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        msg = "could not load literature article metadata"
        raise CaseStudyEvidenceExtractionError(msg) from error
    raw_articles = payload.get("articles") if isinstance(payload, dict) else None
    if not isinstance(raw_articles, list):
        raise CaseStudyEvidenceExtractionError("literature article metadata must contain articles")
    return [LiteratureArticleRecord.model_validate(item) for item in raw_articles]


def _prepare_evidence_root(evidence_root: Path, overwrite: bool) -> None:
    if evidence_root.exists() and not overwrite:
        raise CaseStudyEvidenceExtractionError(
            f"evidence output directory already exists: {evidence_root}"
        )
    if overwrite and evidence_root.exists():
        shutil.rmtree(evidence_root)
    evidence_root.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, payload: BaseModel | dict[str, Any]) -> None:
    data: Any
    if isinstance(payload, BaseModel):
        data = payload.model_dump(mode="json")
    else:
        data = {
            key: [
                item.model_dump(mode="json") if isinstance(item, BaseModel) else item
                for item in value
            ]
            if isinstance(value, list)
            else value
            for key, value in payload.items()
        }
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if _looks_absolute(text):
        raise CaseStudyEvidenceExtractionError("refusing to write absolute paths")
    _atomic_write_text(path, text)


def _write_csv(path: Path, records: list[CaseStudyEvidenceRecord]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            for record in records:
                writer.writerow(
                    {
                        "evidence_id": record.evidence_id,
                        "article_id": record.article_id,
                        "filename": record.source_filename,
                        "section": record.section_title,
                        "residue_raw": record.residue_raw,
                        "residue_name": record.residue_name or "",
                        "residue_number": record.residue_number or "",
                        "target_attributed": str(record.target_attributed).lower(),
                        "residue_owner": record.residue_owner,
                        "residue_owner_confidence": f"{record.residue_owner_confidence:.3f}",
                        "residue_owner_reason": record.residue_owner_reason,
                        "target_mapping_eligible": str(record.target_mapping_eligible).lower(),
                        "evidence_type": record.evidence_type,
                        "experimental_method": record.experimental_method or "",
                        "confidence": f"{record.confidence:.3f}",
                        "source_text": record.source_text,
                        "status": record.status,
                        "warnings": ";".join(record.warnings),
                    }
                )
        text = temporary_path.read_text(encoding="utf-8")
        if _looks_absolute(text):
            raise CaseStudyEvidenceExtractionError("refusing to write absolute paths")
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _write_attribution_audit_csv(
    path: Path,
    records: list[CaseStudyEvidenceRecord],
) -> None:
    rows: list[dict[str, object]] = [
        {
            "evidence_id": record.evidence_id,
            "article_id": record.article_id,
            "raw_residue_text": record.residue_raw,
            "normalized_residue": _normalized_residue(record),
            "source_text": record.source_text,
            "residue_owner": record.residue_owner,
            "residue_owner_confidence": f"{record.residue_owner_confidence:.3f}",
            "residue_owner_reason": record.residue_owner_reason,
            "target_attribution_status": record.target_attribution_status,
            "target_mapping_eligible": str(record.target_mapping_eligible).lower(),
            "evidence_type": record.evidence_type,
            "warnings": ";".join(record.warnings),
        }
        for record in records
    ]
    _write_rows_csv(path, ATTRIBUTION_AUDIT_COLUMNS, rows)


def _write_rows_csv(
    path: Path,
    fieldnames: list[str],
    rows: list[dict[str, object]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        text = temporary_path.read_text(encoding="utf-8")
        if _looks_absolute(text):
            raise CaseStudyEvidenceExtractionError("refusing to write absolute paths")
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _normalized_residue(record: CaseStudyEvidenceRecord) -> str:
    if not record.residue_name or record.residue_number is None:
        return ""
    return f"{record.residue_name}{record.residue_number}"


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _evidence_type(text: str, section_title: str) -> EvidenceType:
    combined = f"{section_title}\n{text}"
    for evidence_type, pattern in EVIDENCE_TYPE_PATTERNS:
        if pattern.search(combined):
            return evidence_type
    return "uncertain"


def _experimental_method(text: str, section_title: str) -> str | None:
    combined = f"{section_title}\n{text}"
    for method, pattern in METHOD_PATTERNS:
        if pattern.search(combined):
            return method
    return None


def _classify_residue_owner(
    *,
    text: str,
    residue_raw: str,
    target_aliases: list[str],
    attributor_rejection_reason: str | None,
) -> tuple[ResidueOwner, float, str]:
    normalized_text = _normalize_target_alias_text(text)
    residue_pattern = _residue_context_regex(residue_raw)
    target_pattern = _target_alias_regex(target_aliases)
    for pattern in SUBSTRATE_PATTERN_TEMPLATES:
        if re.search(_context_pattern(pattern, residue=residue_pattern), normalized_text, re.I):
            return "substrate_or_peptide", 0.95, "explicit_substrate_or_peptide_context"
    comparison_match = re.search(
        _context_pattern(COMPARISON_PREFIX_PATTERN, residue=residue_pattern),
        normalized_text,
    )
    if comparison_match and comparison_match.group("entity").upper() not in _target_alias_tokens(
        target_aliases
    ):
        return "comparison_protein", 0.9, "explicit_non_target_protein_prefix"
    owner_match = re.search(
        _context_pattern(NON_TARGET_OWNER_PATTERN, residue=residue_pattern),
        normalized_text,
    )
    if owner_match and _owner_token(owner_match.group("owner")) not in _target_alias_tokens(
        target_aliases
    ):
        return "other_protein", 0.9, "explicit_non_target_residue_owner"
    if (
        re.search(target_pattern, normalized_text, re.I)
        and ONE_LETTER_CONTEXT_PATTERN.search(normalized_text)
        and re.search(residue_pattern, normalized_text, re.I)
    ):
        return "target_protein", 0.9, "target_article_or_section_active_site_context"
    for pattern in TARGET_PATTERN_TEMPLATES:
        if re.search(
            _context_pattern(pattern, residue=residue_pattern, target=target_pattern),
            normalized_text,
            re.I,
        ):
            return "target_protein", 0.95, "explicit_target_protein_residue_context"
    if (
        attributor_rejection_reason == "comparison_protein_residue"
        and not re.search(target_pattern, normalized_text, re.I)
    ):
        return "comparison_protein", 0.95, "target_attributor_detected_comparison_protein"
    if re.search(target_pattern, normalized_text, re.I):
        return "ambiguous", 0.5, "target_mentioned_without_explicit_residue_ownership"
    return "unresolved", 0.0, "no_residue_owner_context"


def _residue_context_regex(residue_raw: str) -> str:
    match = re.fullmatch(
        r"(?:(?P<chain>[A-Za-z0-9]):)?"
        r"(?P<name>Ala|Arg|Asn|Asp|Cys|Gln|Glu|Gly|His|Ile|Leu|Lys|Met|Phe|Pro|Ser|Thr|Trp|Tyr|Val)"
        r"\s*(?P<number>\d+)(?P<insertion_code>[A-Za-z]?)",
        residue_raw,
        re.I,
    )
    if match is None:
        return re.escape(residue_raw)
    chain = f"{re.escape(match.group('chain'))}\\s*:\\s*" if match.group("chain") else ""
    insertion = re.escape(match.group("insertion_code") or "")
    return rf"{chain}{re.escape(match.group('name'))}\s*{match.group('number')}{insertion}"


def _context_pattern(template: str, *, residue: str, target: str | None = None) -> str:
    pattern = template.replace("{residue}", residue)
    if target is not None:
        pattern = pattern.replace("{target}", target)
    return pattern


def _normalize_target_alias_text(text: str) -> str:
    normalized = text
    for beta in ("β", "Β", "Î²", "╬▓", "\u2424", "\u256c\u2593"):
        normalized = normalized.replace(beta, " beta")
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized


def _target_alias_regex(target_aliases: list[str]) -> str:
    aliases = set(TARGET_BETA_VARIANTS)
    aliases.update(target_aliases)
    normalized = {_normalize_target_alias_text(alias).strip() for alias in aliases if alias.strip()}
    joined_aliases = "|".join(
        re.escape(alias) for alias in sorted(normalized, key=len, reverse=True)
    )
    return rf"(?:{joined_aliases})"


def _target_alias_tokens(target_aliases: list[str]) -> set[str]:
    aliases = set(TARGET_BETA_VARIANTS)
    aliases.update(target_aliases)
    return {
        re.sub(r"[^A-Z0-9]", "", _normalize_target_alias_text(alias).upper())
        for alias in aliases
        if alias.strip()
    }


def _owner_token(owner: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", _normalize_target_alias_text(owner).upper())


def _attribution_status(
    rejection_reason: str | None,
    retain: bool,
    owner: ResidueOwner,
) -> TargetAttributionStatus:
    if owner == "substrate_or_peptide":
        return "substrate_or_peptide"
    if owner in {"other_protein", "ligand"}:
        return "other_protein"
    if owner == "comparison_protein":
        return "comparison_protein"
    if owner != "target_protein":
        return "ambiguous_target"
    if retain:
        return "target_attributed"
    if rejection_reason == "comparison_protein_residue":
        return "comparison_protein"
    return "ambiguous_target"


def _article_qc_counts(
    records: list[CaseStudyEvidenceRecord],
    articles: list[LiteratureArticleRecord],
) -> dict[str, dict[str, int]]:
    by_article: dict[str, list[CaseStudyEvidenceRecord]] = {
        article.article_id: [] for article in articles
    }
    for record in records:
        by_article.setdefault(record.article_id, []).append(record)
    return {
        article_id: {
            "raw_residue_mentions": len(items),
            "normalized_residue_mentions": sum(
                1 for item in items if item.residue_name and item.residue_number is not None
            ),
            "target_protein_residues": sum(
                1 for item in items if item.residue_owner == "target_protein"
            ),
            "substrate_peptide_residues": sum(
                1 for item in items if item.residue_owner == "substrate_or_peptide"
            ),
            "comparison_other_protein_residues": sum(
                1
                for item in items
                if item.residue_owner in {"comparison_protein", "other_protein"}
            ),
            "ambiguous_unresolved_residues": sum(
                1 for item in items if item.residue_owner in {"ambiguous", "unresolved"}
            ),
            "target_mapping_eligible_residues": sum(
                1 for item in items if item.target_mapping_eligible
            ),
        }
        for article_id, items in sorted(by_article.items())
    }


def _section_title(article: StructuredArticle, evidence: EvidenceSpan) -> str:
    for section in article.sections:
        if section.section_id == evidence.source_id:
            return section.title
    return evidence.section_title or "Unknown section"


def _section_id(title: str, index: int) -> str:
    if title.casefold() == "abstract":
        return "abstract-0001"
    return f"section-{index:04d}"


def _evidence_clauses(text: str) -> list[str]:
    clauses = iter_residue_candidate_clauses(text)
    extra = [
        " ".join(match.group(0).split())
        for match in re.finditer(r".+?(?:[.!?](?=\s|$)|$)", text, re.DOTALL)
        if match.group(0).strip()
    ]
    for clause in extra:
        has_residue_like_token = bool(
            RESIDUE_PATTERN.search(clause) or MALFORMED_RESIDUE_PATTERN.search(clause)
            or ONE_LETTER_RESIDUE_PATTERN.search(clause)
        )
        if clause not in clauses and has_residue_like_token:
            if BINDING_OR_EVIDENCE_CONTEXT.search(clause):
                clauses.append(clause)
    return clauses


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    return normalized.startswith("/") or re.search(r"(^|[\s\"'])[A-Za-z]:/", normalized) is not None
