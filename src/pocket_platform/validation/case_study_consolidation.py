"""Consolidate publication case-study residue evidence before structure mapping.

This module converts raw article-level residue evidence records into unique
literature-supported residue positions while preserving every original evidence
record. It does not map residues to PDB coordinates, run Fpocket, rank pockets,
generate grids, or use retrospective ligand information.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig
from pocket_platform.validation.case_study_evidence import CaseStudyEvidenceRecord

SupportCategory = Literal[
    "primary_experimental",
    "secondary_review",
    "computational_only",
    "mixed",
    "uncertain",
]

PRIMARY_EXPERIMENTAL_TYPES = {
    "crystallographic_structural",
    "ligand_or_substrate_contact",
    "catalytic_or_functional",
    "mutagenesis",
    "regulatory_or_allosteric",
}
CSV_COLUMNS = [
    "unique_residue_id",
    "target_id",
    "residue_name",
    "residue_number",
    "normalized_label",
    "total_mentions",
    "supporting_article_count",
    "supporting_article_ids",
    "evidence_record_ids",
    "evidence_types",
    "experimental_methods",
    "support_category",
    "crystallographic_support",
    "ligand_or_substrate_contact_support",
    "catalytic_or_functional_support",
    "mutagenesis_support",
    "regulatory_or_allosteric_support",
    "review_support",
    "computational_support",
    "source_sections",
    "explicitly_reported_chains",
    "conflicts",
    "warnings",
]
UNRESOLVED_CSV_COLUMNS = [
    "evidence_id",
    "residue_raw",
    "article_id",
    "source_text",
    "unresolved_reason",
    "warnings",
]


class CaseStudyEvidenceConsolidationError(RuntimeError):
    """Raised when publication evidence consolidation cannot run technically."""


class UniqueResidueEvidence(BaseModel):
    """Unique normalized residue with full raw evidence provenance."""

    unique_residue_id: str
    target_id: str
    residue_name: str
    residue_number: int
    normalized_label: str
    total_mentions: int = Field(ge=1)
    supporting_article_count: int = Field(ge=1)
    supporting_article_ids: list[str]
    evidence_record_ids: list[str]
    evidence_records: list[CaseStudyEvidenceRecord]
    evidence_types: list[str]
    experimental_methods: list[str]
    support_category: SupportCategory
    crystallographic_support: bool
    ligand_or_substrate_contact_support: bool
    catalytic_or_functional_support: bool
    mutagenesis_support: bool
    regulatory_or_allosteric_support: bool
    review_support: bool
    computational_support: bool
    source_sections: list[str]
    explicitly_reported_chains: list[str]
    conflicts: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class UnresolvedResidueEvidence(BaseModel):
    """Raw residue record that cannot be safely consolidated."""

    evidence_id: str
    residue_raw: str
    article_id: str
    source_text: str
    unresolved_reason: str
    warnings: list[str] = Field(default_factory=list)


class CaseStudyEvidenceConsolidationSummary(BaseModel):
    """Aggregate support statistics for publication tables."""

    target_id: str
    generated_at: str
    total_raw_evidence_records: int = Field(ge=0)
    total_residue_mentions: int = Field(ge=0)
    normalized_residue_mentions: int = Field(ge=0)
    unresolved_or_rejected_mentions: int = Field(ge=0)
    unique_normalized_residue_positions: int = Field(ge=0)
    residues_supported_by_exactly_1_article: int = Field(ge=0)
    residues_supported_by_at_least_2_independent_articles: int = Field(ge=0)
    residues_supported_by_at_least_3_independent_articles: int = Field(ge=0)
    residues_with_primary_experimental_support: int = Field(ge=0)
    residues_with_crystallographic_support: int = Field(ge=0)
    residues_with_mutagenesis_support: int = Field(ge=0)
    residues_with_ligand_or_substrate_contact_support: int = Field(ge=0)
    residues_supported_only_by_review_background_evidence: int = Field(ge=0)
    residues_supported_only_by_computational_evidence: int = Field(ge=0)
    counts_by_evidence_type: dict[str, int] = Field(default_factory=dict)
    counts_by_support_category: dict[str, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class CaseStudyEvidenceConsolidationRunResult(BaseModel):
    """Complete result from publication evidence consolidation."""

    case_study_root: Path
    evidence_root: Path
    unique_residues: list[UniqueResidueEvidence]
    unresolved_records: list[UnresolvedResidueEvidence]
    summary: CaseStudyEvidenceConsolidationSummary


def run_case_study_evidence_consolidation(
    *,
    config_path: Path,
    generated_at: str | None = None,
    overwrite: bool = False,
) -> CaseStudyEvidenceConsolidationRunResult:
    """Consolidate raw publication evidence records into unique residues."""

    config = _load_config(config_path)
    case_root = config_path.parent
    evidence_root = case_root / "evidence"
    _prepare_outputs(evidence_root, overwrite)
    records = _load_raw_evidence(evidence_root)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    unique_residues, unresolved = _consolidate(config, records)
    summary = _summary(config, records, unique_residues, unresolved, timestamp)

    _write_json(
        evidence_root / "unique_residue_evidence.json",
        {
            "unique_residues": unique_residues,
            "unresolved_records": unresolved,
        },
    )
    _write_unique_csv(evidence_root / "unique_residue_evidence.csv", unique_residues)
    _write_unresolved_csv(evidence_root / "unresolved_residue_evidence.csv", unresolved)
    _write_json(evidence_root / "evidence_consolidation_summary.json", summary)
    return CaseStudyEvidenceConsolidationRunResult(
        case_study_root=case_root,
        evidence_root=evidence_root,
        unique_residues=unique_residues,
        unresolved_records=unresolved,
        summary=summary,
    )


def _consolidate(
    config: PublicationCaseStudyConfig,
    records: list[CaseStudyEvidenceRecord],
) -> tuple[list[UniqueResidueEvidence], list[UnresolvedResidueEvidence]]:
    grouped: dict[tuple[str, int, str], list[CaseStudyEvidenceRecord]] = defaultdict(list)
    unresolved: list[UnresolvedResidueEvidence] = []
    for record in sorted(records, key=lambda item: item.evidence_id):
        reason = _unresolved_reason(record)
        if reason:
            unresolved.append(
                UnresolvedResidueEvidence(
                    evidence_id=record.evidence_id,
                    residue_raw=record.residue_raw,
                    article_id=record.article_id,
                    source_text=record.source_text,
                    unresolved_reason=reason,
                    warnings=record.warnings,
                )
            )
            continue
        group_key = (
            record.residue_name or "",
            record.residue_number or 0,
            config.case_study_id,
        )
        grouped[group_key].append(record)

    conflicts_by_number = _same_number_conflicts(grouped)
    unique_residues = [
        _unique_residue(
            config=config,
            key=key,
            records=items,
            conflicts=conflicts_by_number.get((key[1], key[2]), []),
        )
        for key, items in sorted(grouped.items(), key=lambda item: (item[0][1], item[0][0]))
    ]
    return unique_residues, unresolved


def _unique_residue(
    *,
    config: PublicationCaseStudyConfig,
    key: tuple[str, int, str],
    records: list[CaseStudyEvidenceRecord],
    conflicts: list[str],
) -> UniqueResidueEvidence:
    residue_name, residue_number, target_id = key
    sorted_records = sorted(records, key=lambda item: item.evidence_id)
    evidence_types = _sorted_unique(record.evidence_type for record in sorted_records)
    methods = _sorted_unique(
        record.experimental_method for record in sorted_records if record.experimental_method
    )
    chains = _sorted_unique(record.chain_id for record in sorted_records if record.chain_id)
    warnings = sorted({warning for record in sorted_records for warning in record.warnings})
    if len(chains) > 1:
        conflicts = sorted([*conflicts, "multiple_explicit_literature_chains"])
    return UniqueResidueEvidence(
        unique_residue_id=f"{target_id}:{residue_name}{residue_number}",
        target_id=config.case_study_id,
        residue_name=residue_name,
        residue_number=residue_number,
        normalized_label=f"{residue_name}{residue_number}",
        total_mentions=len(sorted_records),
        supporting_article_count=len({record.article_id for record in sorted_records}),
        supporting_article_ids=_sorted_unique(record.article_id for record in sorted_records),
        evidence_record_ids=[record.evidence_id for record in sorted_records],
        evidence_records=sorted_records,
        evidence_types=evidence_types,
        experimental_methods=methods,
        support_category=_support_category(evidence_types),
        crystallographic_support="crystallographic_structural" in evidence_types,
        ligand_or_substrate_contact_support="ligand_or_substrate_contact" in evidence_types,
        catalytic_or_functional_support="catalytic_or_functional" in evidence_types,
        mutagenesis_support="mutagenesis" in evidence_types,
        regulatory_or_allosteric_support="regulatory_or_allosteric" in evidence_types,
        review_support="review_or_background" in evidence_types,
        computational_support="computational_only" in evidence_types,
        source_sections=_sorted_unique(record.section_title for record in sorted_records),
        explicitly_reported_chains=chains,
        conflicts=sorted(set(conflicts)),
        warnings=warnings,
    )


def _unresolved_reason(record: CaseStudyEvidenceRecord) -> str | None:
    if record.status != "accepted":
        return f"record_status_{record.status}"
    if not record.target_mapping_eligible:
        return f"mapping_ineligible_{record.residue_owner}"
    if not record.target_attributed:
        return "not_target_attributed"
    if not record.residue_name or record.residue_number is None:
        return "residue_not_confidently_normalized"
    return None


def _same_number_conflicts(
    grouped: dict[tuple[str, int, str], list[CaseStudyEvidenceRecord]],
) -> dict[tuple[int, str], list[str]]:
    names_by_number: dict[tuple[int, str], set[str]] = defaultdict(set)
    for name, number, target_id in grouped:
        names_by_number[(number, target_id)].add(name)
    conflicts: dict[tuple[int, str], list[str]] = {}
    for key, names in names_by_number.items():
        if len(names) > 1:
            labels = ",".join(f"{name}{key[0]}" for name in sorted(names))
            conflicts[key] = [f"same_residue_number_different_names:{labels}"]
    return conflicts


def _support_category(evidence_types: list[str]) -> SupportCategory:
    types = set(evidence_types)
    experimental = bool(types & PRIMARY_EXPERIMENTAL_TYPES)
    review = types == {"review_or_background"}
    computational = types == {"computational_only"}
    uncertain = not types or types == {"uncertain"}
    if uncertain:
        return "uncertain"
    if review:
        return "secondary_review"
    if computational:
        return "computational_only"
    if experimental and (("review_or_background" in types) or ("computational_only" in types)):
        return "mixed"
    if experimental:
        return "primary_experimental"
    return "uncertain"


def _summary(
    config: PublicationCaseStudyConfig,
    records: list[CaseStudyEvidenceRecord],
    unique_residues: list[UniqueResidueEvidence],
    unresolved: list[UnresolvedResidueEvidence],
    generated_at: str,
) -> CaseStudyEvidenceConsolidationSummary:
    evidence_type_counts = Counter(
        evidence_type for residue in unique_residues for evidence_type in residue.evidence_types
    )
    support_counts = Counter(residue.support_category for residue in unique_residues)
    return CaseStudyEvidenceConsolidationSummary(
        target_id=config.case_study_id,
        generated_at=generated_at,
        total_raw_evidence_records=len(records),
        total_residue_mentions=len(records),
        normalized_residue_mentions=sum(residue.total_mentions for residue in unique_residues),
        unresolved_or_rejected_mentions=len(unresolved),
        unique_normalized_residue_positions=len(unique_residues),
        residues_supported_by_exactly_1_article=sum(
            1 for residue in unique_residues if residue.supporting_article_count == 1
        ),
        residues_supported_by_at_least_2_independent_articles=sum(
            1 for residue in unique_residues if residue.supporting_article_count >= 2
        ),
        residues_supported_by_at_least_3_independent_articles=sum(
            1 for residue in unique_residues if residue.supporting_article_count >= 3
        ),
        residues_with_primary_experimental_support=sum(
            1
            for residue in unique_residues
            if residue.support_category in {"primary_experimental", "mixed"}
        ),
        residues_with_crystallographic_support=sum(
            1 for residue in unique_residues if residue.crystallographic_support
        ),
        residues_with_mutagenesis_support=sum(
            1 for residue in unique_residues if residue.mutagenesis_support
        ),
        residues_with_ligand_or_substrate_contact_support=sum(
            1 for residue in unique_residues if residue.ligand_or_substrate_contact_support
        ),
        residues_supported_only_by_review_background_evidence=sum(
            1 for residue in unique_residues if residue.support_category == "secondary_review"
        ),
        residues_supported_only_by_computational_evidence=sum(
            1 for residue in unique_residues if residue.support_category == "computational_only"
        ),
        counts_by_evidence_type=dict(sorted(evidence_type_counts.items())),
        counts_by_support_category=dict(sorted(support_counts.items())),
        warnings=[],
    )


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        msg = f"could not load case-study config: {path}"
        raise CaseStudyEvidenceConsolidationError(msg) from error


def _load_raw_evidence(evidence_root: Path) -> list[CaseStudyEvidenceRecord]:
    path = evidence_root / "literature_evidence.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyEvidenceConsolidationError("could not load literature evidence") from error
    raw_records = payload.get("records") if isinstance(payload, dict) else None
    if not isinstance(raw_records, list):
        raise CaseStudyEvidenceConsolidationError("literature evidence must contain records")
    return [CaseStudyEvidenceRecord.model_validate(item) for item in raw_records]


def _prepare_outputs(evidence_root: Path, overwrite: bool) -> None:
    paths = [
        evidence_root / "unique_residue_evidence.json",
        evidence_root / "unique_residue_evidence.csv",
        evidence_root / "unresolved_residue_evidence.csv",
        evidence_root / "evidence_consolidation_summary.json",
    ]
    existing = [path for path in paths if path.exists()]
    if existing and not overwrite:
        raise CaseStudyEvidenceConsolidationError("consolidation outputs already exist")
    if overwrite:
        for path in existing:
            path.unlink()
    evidence_root.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, payload: BaseModel | dict[str, Any]) -> None:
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
        raise CaseStudyEvidenceConsolidationError("refusing to write absolute paths")
    _atomic_write_text(path, text)


def _write_unique_csv(path: Path, unique_residues: list[UniqueResidueEvidence]) -> None:
    rows = [
        {
            "unique_residue_id": item.unique_residue_id,
            "target_id": item.target_id,
            "residue_name": item.residue_name,
            "residue_number": item.residue_number,
            "normalized_label": item.normalized_label,
            "total_mentions": item.total_mentions,
            "supporting_article_count": item.supporting_article_count,
            "supporting_article_ids": _join(item.supporting_article_ids),
            "evidence_record_ids": _join(item.evidence_record_ids),
            "evidence_types": _join(item.evidence_types),
            "experimental_methods": _join(item.experimental_methods),
            "support_category": item.support_category,
            "crystallographic_support": _bool(item.crystallographic_support),
            "ligand_or_substrate_contact_support": _bool(item.ligand_or_substrate_contact_support),
            "catalytic_or_functional_support": _bool(item.catalytic_or_functional_support),
            "mutagenesis_support": _bool(item.mutagenesis_support),
            "regulatory_or_allosteric_support": _bool(item.regulatory_or_allosteric_support),
            "review_support": _bool(item.review_support),
            "computational_support": _bool(item.computational_support),
            "source_sections": _join(item.source_sections),
            "explicitly_reported_chains": _join(item.explicitly_reported_chains),
            "conflicts": _join(item.conflicts),
            "warnings": _join(item.warnings),
        }
        for item in unique_residues
    ]
    _write_csv(path, CSV_COLUMNS, rows)


def _write_unresolved_csv(path: Path, unresolved: list[UnresolvedResidueEvidence]) -> None:
    rows = [
        {
            "evidence_id": item.evidence_id,
            "residue_raw": item.residue_raw,
            "article_id": item.article_id,
            "source_text": item.source_text,
            "unresolved_reason": item.unresolved_reason,
            "warnings": _join(item.warnings),
        }
        for item in unresolved
    ]
    _write_csv(path, UNRESOLVED_CSV_COLUMNS, rows)


def _write_csv(path: Path, fieldnames: list[str], rows: Iterable[Mapping[str, object]]) -> None:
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
            raise CaseStudyEvidenceConsolidationError("refusing to write absolute paths")
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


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


def _sorted_unique(values: Iterable[object]) -> list[str]:
    return sorted({str(value) for value in values if value})


def _join(values: list[str]) -> str:
    return ";".join(values)


def _bool(value: bool) -> str:
    return "true" if value else "false"


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
