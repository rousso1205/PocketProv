"""Publication evidence-to-geometry matching for isolated case studies.

This layer compares fixed Fpocket candidate residue sets with successfully
mapped literature-supported residues. It does not run Fpocket, regenerate
geometry, rank pockets, generate grids, or consult retrospective ligand
validation metadata.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.config import AppSettings
from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig
from pocket_platform.validation.case_study_fpocket import PublicationFpocketCandidate
from pocket_platform.validation.case_study_mapping import (
    CandidateMappingExport,
    PublicationResidueMapping,
)

MappingExclusionStatus = Literal[
    "unmapped",
    "ambiguous",
    "identity_mismatch",
    "structure_missing",
    "mapping_error",
]

METRIC_COLUMNS = [
    "pocket_id",
    "fpocket_native_rank",
    "fpocket_score",
    "druggability_score",
    "pocket_residue_count",
    "mapped_literature_residue_count",
    "matched_residue_count",
    "recall",
    "precision",
    "jaccard",
    "f1",
    "primary_experimental_recall",
    "crystallographic_recall",
    "mutagenesis_recall",
    "ligand_contact_recall",
    "catalytic_functional_recall",
    "multi_article_ge2_recall",
    "multi_article_ge3_recall",
    "matched_article_count",
    "matched_article_fraction",
    "accepted",
    "rankable",
    "rejection_reason",
]
MATCHED_COLUMNS = [
    "pocket_id",
    "unique_residue_id",
    "mapped_chain",
    "mapped_residue_name",
    "mapped_residue_number",
    "insertion_code",
    "support_category",
    "supporting_article_count",
    "evidence_types",
    "supporting_article_ids",
]
UNMATCHED_COLUMNS = [
    "unique_residue_id",
    "mapped_chain",
    "mapped_residue_name",
    "mapped_residue_number",
    "insertion_code",
    "support_category",
    "supporting_article_count",
    "evidence_types",
    "supporting_article_ids",
]


class CaseStudyEvidenceGeometryError(RuntimeError):
    """Raised when publication evidence-to-geometry matching cannot run."""


class StructureResidueKey(BaseModel, frozen=True):
    """Full structure residue identity used for exact overlap comparisons."""

    chain_id: str | None = None
    residue_name: str
    residue_number: int
    insertion_code: str | None = None

    @property
    def label(self) -> str:
        """Return a deterministic chain-aware residue label."""

        return (
            f"{self.chain_id or ''}:{self.residue_name}:"
            f"{self.residue_number}{self.insertion_code or ''}"
        )


class MappedEvidenceResidue(BaseModel):
    """Successfully mapped literature residue retained for overlap analysis."""

    unique_residue_id: str
    residue: StructureResidueKey
    support_category: str
    supporting_article_count: int = Field(ge=0)
    supporting_article_ids: list[str] = Field(default_factory=list)
    evidence_types: list[str] = Field(default_factory=list)
    primary_experimental_support: bool
    crystallographic_support: bool
    mutagenesis_support: bool
    ligand_or_substrate_contact_support: bool
    catalytic_or_functional_support: bool


class ExcludedEvidenceResidue(BaseModel):
    """Literature residue unavailable for direct structure-overlap analysis."""

    unique_residue_id: str
    mapping_status: MappingExclusionStatus
    reason: str


class EvidenceSubgroupMetric(BaseModel):
    """Overlap metric for one descriptive evidence subgroup."""

    available_mapped_residues: int = Field(ge=0)
    matched_residues: int = Field(ge=0)
    recall: float | None = Field(default=None, ge=0.0, le=1.0)
    unavailable_reason: str | None = None


class EvidenceGeometryMetric(BaseModel):
    """One fixed Fpocket pocket compared with mapped literature evidence."""

    pocket_id: str
    fpocket_native_rank: int = Field(ge=1)
    fpocket_score: float | None = None
    druggability_score: float | None = None
    pocket_residue_count: int = Field(ge=0)
    mapped_literature_residue_count: int = Field(ge=0)
    matched_residue_count: int = Field(ge=0)
    matched_literature_residues: list[str] = Field(default_factory=list)
    unmatched_mapped_literature_residues: list[str] = Field(default_factory=list)
    pocket_only_residue_count: int = Field(ge=0)
    recall: float | None = Field(default=None, ge=0.0, le=1.0)
    precision: float | None = Field(default=None, ge=0.0, le=1.0)
    jaccard: float | None = Field(default=None, ge=0.0, le=1.0)
    f1: float | None = Field(default=None, ge=0.0, le=1.0)
    metric_unavailable_reasons: dict[str, str] = Field(default_factory=dict)
    evidence_subgroups: dict[str, EvidenceSubgroupMetric] = Field(default_factory=dict)
    matched_article_ids: list[str] = Field(default_factory=list)
    matched_article_count: int = Field(ge=0)
    matched_article_fraction: float | None = Field(default=None, ge=0.0, le=1.0)
    accepted: bool
    rankable: bool
    rejection_reason: str | None = None


class EvidenceGeometrySummary(BaseModel):
    """Aggregate publication statistics for evidence-to-geometry matching."""

    target_id: str
    generated_at: str
    total_fpocket_candidates: int = Field(ge=0)
    rankable_candidates: int = Field(ge=0)
    candidates_with_at_least_one_literature_residue_match: int = Field(ge=0)
    mapped_literature_residue_count: int = Field(ge=0)
    evidence_unavailable_for_overlap_count: int = Field(ge=0)
    maximum_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    maximum_recall_pocket_id: str | None = None
    maximum_precision: float | None = Field(default=None, ge=0.0, le=1.0)
    maximum_precision_pocket_id: str | None = None
    maximum_jaccard: float | None = Field(default=None, ge=0.0, le=1.0)
    maximum_jaccard_pocket_id: str | None = None
    maximum_f1: float | None = Field(default=None, ge=0.0, le=1.0)
    maximum_f1_pocket_id: str | None = None
    candidates_matching_primary_experimental_residue: int = Field(ge=0)
    candidates_matching_mutagenesis_supported_residue: int = Field(ge=0)
    candidates_matching_residues_from_at_least_2_articles: int = Field(ge=0)
    mapped_literature_residues_not_matched_by_any_pocket: int = Field(ge=0)
    jaccard_acceptance_threshold: float = Field(ge=0.0, le=1.0)
    terminology: str = "evidence_correspondence_not_retrospective_validation"
    warnings: list[str] = Field(default_factory=list)


class EvidenceGeometryRunResult(BaseModel):
    """Complete isolated evidence-to-geometry matching result."""

    case_study_root: Path
    matching_root: Path
    metrics: list[EvidenceGeometryMetric]
    summary: EvidenceGeometrySummary
    mapped_evidence_residues: list[MappedEvidenceResidue]
    excluded_evidence_residues: list[ExcludedEvidenceResidue]


def run_case_study_evidence_geometry_matching(
    *,
    config_path: Path,
    settings: AppSettings | None = None,
    generated_at: str | None = None,
    overwrite: bool = False,
) -> EvidenceGeometryRunResult:
    """Compare fixed Fpocket pockets with mapped literature evidence."""

    config = _load_config(config_path)
    case_root = config_path.parent
    matching_root = case_root / "matching"
    _prepare_matching_root(matching_root, overwrite)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    resolved_settings = settings or AppSettings()
    mapped, excluded = _load_mapped_evidence(case_root)
    candidates = _load_candidates(case_root)
    pocket_residues = _load_pocket_residues(case_root)
    metrics = _metrics(
        candidates=candidates,
        pocket_residues=pocket_residues,
        mapped=mapped,
        jaccard_threshold=resolved_settings.pocket_matching.pocket_jaccard_threshold,
    )
    summary = _summary(
        config=config,
        metrics=metrics,
        mapped=mapped,
        excluded=excluded,
        generated_at=timestamp,
        jaccard_threshold=resolved_settings.pocket_matching.pocket_jaccard_threshold,
    )
    _write_outputs(matching_root, metrics, summary, mapped)
    return EvidenceGeometryRunResult(
        case_study_root=case_root,
        matching_root=matching_root,
        metrics=metrics,
        summary=summary,
        mapped_evidence_residues=mapped,
        excluded_evidence_residues=excluded,
    )


def _metrics(
    *,
    candidates: list[PublicationFpocketCandidate],
    pocket_residues: dict[str, set[StructureResidueKey]],
    mapped: list[MappedEvidenceResidue],
    jaccard_threshold: float,
) -> list[EvidenceGeometryMetric]:
    literature_by_key = {item.residue: item for item in mapped}
    literature_keys = set(literature_by_key)
    literature_ids_by_key = {item.residue: item.unique_residue_id for item in mapped}
    literature_ids = {item.unique_residue_id for item in mapped}
    all_article_ids = sorted(
        {article for item in mapped for article in item.supporting_article_ids}
    )
    results: list[EvidenceGeometryMetric] = []
    for candidate in sorted(candidates, key=lambda item: item.native_fpocket_rank):
        pocket_keys = pocket_residues.get(candidate.pocket_id, set())
        matched_keys = literature_keys & pocket_keys
        matched_ids = sorted({literature_ids_by_key[key] for key in matched_keys})
        unmatched_ids = sorted(literature_ids - set(matched_ids))
        pocket_only_residue_count = len(pocket_keys - matched_keys)
        jaccard_denominator = len(literature_ids) + pocket_only_residue_count
        reasons: dict[str, str] = {}
        recall = _ratio(
            len(matched_ids),
            len(literature_ids),
            "no_mapped_literature_residues",
            reasons,
            "recall",
        )
        precision = _ratio(
            len(matched_ids),
            len(pocket_keys),
            "candidate_has_no_pocket_residues",
            reasons,
            "precision",
        )
        jaccard = _ratio(
            len(matched_ids),
            jaccard_denominator,
            "no_literature_or_pocket_residues",
            reasons,
            "jaccard",
        )
        f1 = _f1(precision, recall, reasons)
        subgroups = _subgroup_metrics(mapped, matched_keys)
        matched_article_ids = sorted(
            {
                article_id
                for key in matched_keys
                for article_id in literature_by_key[key].supporting_article_ids
            }
        )
        matched_fraction = (
            len(matched_article_ids) / len(all_article_ids) if all_article_ids else None
        )
        rankable = bool(matched_keys)
        rejection_reason = _rejection_reason(
            mapped_count=len(literature_ids),
            matched_count=len(matched_ids),
            jaccard=jaccard,
            jaccard_threshold=jaccard_threshold,
        )
        results.append(
            EvidenceGeometryMetric(
                pocket_id=candidate.pocket_id,
                fpocket_native_rank=candidate.native_fpocket_rank,
                fpocket_score=candidate.fpocket_score,
                druggability_score=candidate.druggability_score,
                pocket_residue_count=len(pocket_keys),
                mapped_literature_residue_count=len(literature_ids),
                matched_residue_count=len(matched_ids),
                matched_literature_residues=matched_ids,
                unmatched_mapped_literature_residues=unmatched_ids,
                pocket_only_residue_count=pocket_only_residue_count,
                recall=recall,
                precision=precision,
                jaccard=jaccard,
                f1=f1,
                metric_unavailable_reasons=reasons,
                evidence_subgroups=subgroups,
                matched_article_ids=matched_article_ids,
                matched_article_count=len(matched_article_ids),
                matched_article_fraction=matched_fraction,
                accepted=rejection_reason is None,
                rankable=rankable,
                rejection_reason=rejection_reason,
            )
        )
    return results


def _subgroup_metrics(
    mapped: list[MappedEvidenceResidue],
    matched_keys: set[StructureResidueKey],
) -> dict[str, EvidenceSubgroupMetric]:
    definitions: dict[str, Callable[[MappedEvidenceResidue], bool]] = {
        "primary_experimental": lambda item: item.primary_experimental_support,
        "crystallographic": lambda item: item.crystallographic_support,
        "mutagenesis": lambda item: item.mutagenesis_support,
        "ligand_contact": lambda item: item.ligand_or_substrate_contact_support,
        "catalytic_functional": lambda item: item.catalytic_or_functional_support,
        "multi_article_ge2": lambda item: item.supporting_article_count >= 2,
        "multi_article_ge3": lambda item: item.supporting_article_count >= 3,
    }
    metrics: dict[str, EvidenceSubgroupMetric] = {}
    for name, predicate in definitions.items():
        subgroup = [item for item in mapped if predicate(item)]
        subgroup_ids = {item.unique_residue_id for item in subgroup}
        matched_ids = {
            item.unique_residue_id for item in subgroup if item.residue in matched_keys
        }
        if subgroup:
            metrics[name] = EvidenceSubgroupMetric(
                available_mapped_residues=len(subgroup_ids),
                matched_residues=len(matched_ids),
                recall=len(matched_ids) / len(subgroup_ids),
            )
        else:
            metrics[name] = EvidenceSubgroupMetric(
                available_mapped_residues=0,
                matched_residues=0,
                recall=None,
                unavailable_reason="no_mapped_residues_in_subgroup",
            )
    return metrics


def _summary(
    *,
    config: PublicationCaseStudyConfig,
    metrics: list[EvidenceGeometryMetric],
    mapped: list[MappedEvidenceResidue],
    excluded: list[ExcludedEvidenceResidue],
    generated_at: str,
    jaccard_threshold: float,
) -> EvidenceGeometrySummary:
    matched_any = {
        residue for metric in metrics for residue in metric.matched_literature_residues
    }
    return EvidenceGeometrySummary(
        target_id=config.case_study_id,
        generated_at=generated_at,
        total_fpocket_candidates=len(metrics),
        rankable_candidates=sum(1 for metric in metrics if metric.rankable),
        candidates_with_at_least_one_literature_residue_match=sum(
            1 for metric in metrics if metric.matched_residue_count > 0
        ),
        mapped_literature_residue_count=len({item.unique_residue_id for item in mapped}),
        evidence_unavailable_for_overlap_count=len(excluded),
        maximum_recall=_max_metric(metrics, "recall")[0],
        maximum_recall_pocket_id=_max_metric(metrics, "recall")[1],
        maximum_precision=_max_metric(metrics, "precision")[0],
        maximum_precision_pocket_id=_max_metric(metrics, "precision")[1],
        maximum_jaccard=_max_metric(metrics, "jaccard")[0],
        maximum_jaccard_pocket_id=_max_metric(metrics, "jaccard")[1],
        maximum_f1=_max_metric(metrics, "f1")[0],
        maximum_f1_pocket_id=_max_metric(metrics, "f1")[1],
        candidates_matching_primary_experimental_residue=_matching_subgroup_count(
            metrics, "primary_experimental"
        ),
        candidates_matching_mutagenesis_supported_residue=_matching_subgroup_count(
            metrics, "mutagenesis"
        ),
        candidates_matching_residues_from_at_least_2_articles=_matching_subgroup_count(
            metrics, "multi_article_ge2"
        ),
        mapped_literature_residues_not_matched_by_any_pocket=len(
            {item.unique_residue_id for item in mapped} - matched_any
        ),
        jaccard_acceptance_threshold=jaccard_threshold,
        warnings=_summary_warnings(mapped),
    )


def _load_mapped_evidence(
    case_root: Path,
) -> tuple[list[MappedEvidenceResidue], list[ExcludedEvidenceResidue]]:
    path = case_root / "mapping" / "residue_mapping.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyEvidenceGeometryError("could not load residue_mapping.json") from error
    raw = payload.get("mappings") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyEvidenceGeometryError("residue_mapping.json must contain mappings")
    mapped: list[MappedEvidenceResidue] = []
    excluded: list[ExcludedEvidenceResidue] = []
    for item in [PublicationResidueMapping.model_validate(record) for record in raw]:
        if item.mapping_status == "mapped" and _has_complete_mapped_identity(item):
            mapped.append(_mapped_from_resolved_mapping(item))
        elif item.mapping_status == "ambiguous" and item.candidate_mappings:
            mapped.extend(_mapped_from_ambiguous_candidates(item))
        else:
            status: MappingExclusionStatus = (
                item.mapping_status if item.mapping_status != "mapped" else "mapping_error"
            )
            excluded.append(
                ExcludedEvidenceResidue(
                    unique_residue_id=item.unique_residue_id,
                    mapping_status=status,
                    reason="not_successfully_mapped_for_direct_overlap",
                )
            )
    return (
        sorted(mapped, key=lambda item: item.unique_residue_id),
        sorted(excluded, key=lambda item: item.unique_residue_id),
    )


def _mapped_from_resolved_mapping(item: PublicationResidueMapping) -> MappedEvidenceResidue:
    return _mapped_evidence_residue(
        item=item,
        residue=StructureResidueKey(
            chain_id=item.mapped_chain,
            residue_name=item.mapped_pdb_residue_name or "",
            residue_number=item.mapped_pdb_residue_number or 0,
            insertion_code=item.insertion_code,
        ),
    )


def _mapped_from_ambiguous_candidates(
    item: PublicationResidueMapping,
) -> list[MappedEvidenceResidue]:
    return [
        _mapped_evidence_residue(
            item=item,
            residue=StructureResidueKey(
                chain_id=candidate.chain_id,
                residue_name=candidate.residue_name,
                residue_number=candidate.residue_number,
                insertion_code=candidate.insertion_code,
            ),
        )
        for candidate in sorted(
            item.candidate_mappings,
            key=_candidate_mapping_sort_key,
        )
    ]


def _mapped_evidence_residue(
    *,
    item: PublicationResidueMapping,
    residue: StructureResidueKey,
) -> MappedEvidenceResidue:
    source = item.source_unique_residue
    return MappedEvidenceResidue(
        unique_residue_id=item.unique_residue_id,
        residue=residue,
        support_category=item.support_category,
        supporting_article_count=item.supporting_article_count,
        supporting_article_ids=source.supporting_article_ids,
        evidence_types=source.evidence_types,
        primary_experimental_support=item.support_category in {"primary_experimental", "mixed"},
        crystallographic_support=source.crystallographic_support,
        mutagenesis_support=source.mutagenesis_support,
        ligand_or_substrate_contact_support=source.ligand_or_substrate_contact_support,
        catalytic_or_functional_support=source.catalytic_or_functional_support,
    )


def _candidate_mapping_sort_key(
    item: CandidateMappingExport,
) -> tuple[str, int, str, str]:
    return (
        item.chain_id or "",
        item.residue_number,
        item.insertion_code or "",
        item.residue_name,
    )


def _load_candidates(case_root: Path) -> list[PublicationFpocketCandidate]:
    path = case_root / "fpocket" / "fpocket_candidates.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyEvidenceGeometryError("could not load fpocket_candidates.json") from error
    raw = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyEvidenceGeometryError("fpocket_candidates.json must contain candidates")
    return [PublicationFpocketCandidate.model_validate(item) for item in raw]


def _load_pocket_residues(case_root: Path) -> dict[str, set[StructureResidueKey]]:
    path = case_root / "fpocket" / "pocket_residues.csv"
    try:
        rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    except OSError as error:
        raise CaseStudyEvidenceGeometryError("could not load pocket_residues.csv") from error
    residues: dict[str, set[StructureResidueKey]] = {}
    for row in rows:
        pocket_id = row.get("pocket_id", "").strip()
        if not pocket_id:
            raise CaseStudyEvidenceGeometryError("pocket_residues.csv has empty pocket_id")
        try:
            residue_number = int(row.get("residue_number", ""))
        except ValueError as error:
            msg = "pocket residue number must be an integer"
            raise CaseStudyEvidenceGeometryError(msg) from error
        residues.setdefault(pocket_id, set()).add(
            StructureResidueKey(
                chain_id=row.get("chain") or None,
                residue_name=row.get("residue_name", "").strip(),
                residue_number=residue_number,
                insertion_code=row.get("insertion_code") or None,
            )
        )
    return residues


def _write_outputs(
    matching_root: Path,
    metrics: list[EvidenceGeometryMetric],
    summary: EvidenceGeometrySummary,
    mapped: list[MappedEvidenceResidue],
) -> None:
    _write_json(matching_root / "evidence_geometry_metrics.json", {"metrics": metrics})
    _write_metrics_csv(matching_root / "evidence_geometry_metrics.csv", metrics)
    _write_matched_csv(matching_root / "matched_residues.csv", metrics, mapped)
    _write_unmatched_csv(matching_root / "unmatched_mapped_residues.csv", metrics, mapped)
    _write_json(matching_root / "evidence_geometry_summary.json", summary)


def _write_metrics_csv(path: Path, metrics: list[EvidenceGeometryMetric]) -> None:
    rows = [
        {
            "pocket_id": metric.pocket_id,
            "fpocket_native_rank": metric.fpocket_native_rank,
            "fpocket_score": _csv_optional(metric.fpocket_score),
            "druggability_score": _csv_optional(metric.druggability_score),
            "pocket_residue_count": metric.pocket_residue_count,
            "mapped_literature_residue_count": metric.mapped_literature_residue_count,
            "matched_residue_count": metric.matched_residue_count,
            "recall": _csv_optional(metric.recall),
            "precision": _csv_optional(metric.precision),
            "jaccard": _csv_optional(metric.jaccard),
            "f1": _csv_optional(metric.f1),
            "primary_experimental_recall": _csv_subgroup(metric, "primary_experimental"),
            "crystallographic_recall": _csv_subgroup(metric, "crystallographic"),
            "mutagenesis_recall": _csv_subgroup(metric, "mutagenesis"),
            "ligand_contact_recall": _csv_subgroup(metric, "ligand_contact"),
            "catalytic_functional_recall": _csv_subgroup(metric, "catalytic_functional"),
            "multi_article_ge2_recall": _csv_subgroup(metric, "multi_article_ge2"),
            "multi_article_ge3_recall": _csv_subgroup(metric, "multi_article_ge3"),
            "matched_article_count": metric.matched_article_count,
            "matched_article_fraction": _csv_optional(metric.matched_article_fraction),
            "accepted": _bool(metric.accepted),
            "rankable": _bool(metric.rankable),
            "rejection_reason": metric.rejection_reason or "",
        }
        for metric in metrics
    ]
    _write_csv(path, METRIC_COLUMNS, rows)


def _write_matched_csv(
    path: Path,
    metrics: list[EvidenceGeometryMetric],
    mapped: list[MappedEvidenceResidue],
) -> None:
    mapped_by_id = _first_mapped_residue_by_unique_id(mapped)
    rows = [
        _residue_row(pocket_id=metric.pocket_id, residue=mapped_by_id[residue_id])
        for metric in metrics
        for residue_id in metric.matched_literature_residues
    ]
    _write_csv(path, MATCHED_COLUMNS, rows)


def _write_unmatched_csv(
    path: Path,
    metrics: list[EvidenceGeometryMetric],
    mapped: list[MappedEvidenceResidue],
) -> None:
    matched_any = {
        residue_id
        for metric in metrics
        for residue_id in metric.matched_literature_residues
    }
    rows = [
        _residue_row(pocket_id=None, residue=residue)
        for residue in _first_mapped_residue_by_unique_id(mapped).values()
        if residue.unique_residue_id not in matched_any
    ]
    _write_csv(path, UNMATCHED_COLUMNS, rows)


def _residue_row(
    *,
    pocket_id: str | None,
    residue: MappedEvidenceResidue,
) -> dict[str, object]:
    row = {
        "unique_residue_id": residue.unique_residue_id,
        "mapped_chain": residue.residue.chain_id or "",
        "mapped_residue_name": residue.residue.residue_name,
        "mapped_residue_number": residue.residue.residue_number,
        "insertion_code": residue.residue.insertion_code or "",
        "support_category": residue.support_category,
        "supporting_article_count": residue.supporting_article_count,
        "evidence_types": ";".join(residue.evidence_types),
        "supporting_article_ids": ";".join(residue.supporting_article_ids),
    }
    if pocket_id is not None:
        return {"pocket_id": pocket_id, **row}
    return row


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        msg = f"could not load case-study config: {path}"
        raise CaseStudyEvidenceGeometryError(msg) from error


def _prepare_matching_root(matching_root: Path, overwrite: bool) -> None:
    paths = [
        matching_root / "evidence_geometry_metrics.json",
        matching_root / "evidence_geometry_metrics.csv",
        matching_root / "matched_residues.csv",
        matching_root / "unmatched_mapped_residues.csv",
        matching_root / "evidence_geometry_summary.json",
    ]
    existing = [path for path in paths if path.exists()]
    if existing and not overwrite:
        raise CaseStudyEvidenceGeometryError("evidence-to-geometry outputs already exist")
    if overwrite:
        for path in existing:
            path.unlink()
    matching_root.mkdir(parents=True, exist_ok=True)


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
        raise CaseStudyEvidenceGeometryError("refusing to write absolute paths")
    _atomic_write_text(path, text)


def _write_csv(path: Path, fieldnames: list[str], rows: Sequence[Mapping[str, object]]) -> None:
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
            raise CaseStudyEvidenceGeometryError("refusing to write absolute paths")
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


def _has_complete_mapped_identity(item: PublicationResidueMapping) -> bool:
    return (
        item.mapped_pdb_residue_name is not None
        and item.mapped_pdb_residue_number is not None
    )


def _first_mapped_residue_by_unique_id(
    mapped: list[MappedEvidenceResidue],
) -> dict[str, MappedEvidenceResidue]:
    by_id: dict[str, MappedEvidenceResidue] = {}
    for item in sorted(
        mapped,
        key=lambda residue: (
            residue.unique_residue_id,
            residue.residue.chain_id or "",
            residue.residue.residue_number,
            residue.residue.insertion_code or "",
            residue.residue.residue_name,
        ),
    ):
        by_id.setdefault(item.unique_residue_id, item)
    return by_id


def _summary_warnings(mapped: list[MappedEvidenceResidue]) -> list[str]:
    unique_count = len({item.unique_residue_id for item in mapped})
    if unique_count < len(mapped):
        return [
            "ambiguous_equivalent_chain_mappings_evaluated_without_resolution",
            "overlap_metrics_count_unique_literature_residue_identities",
        ]
    return []


def _ratio(
    numerator: int,
    denominator: int,
    unavailable_reason: str,
    reasons: dict[str, str],
    key: str,
) -> float | None:
    if denominator == 0:
        reasons[key] = unavailable_reason
        return None
    return numerator / denominator


def _f1(
    precision: float | None,
    recall: float | None,
    reasons: dict[str, str],
) -> float | None:
    if precision is None or recall is None:
        reasons["f1"] = "precision_or_recall_unavailable"
        return None
    if precision + recall == 0:
        reasons["f1"] = "precision_plus_recall_is_zero"
        return None
    return 2 * precision * recall / (precision + recall)


def _rejection_reason(
    *,
    mapped_count: int,
    matched_count: int,
    jaccard: float | None,
    jaccard_threshold: float,
) -> str | None:
    if mapped_count == 0:
        return "zero_literature_residue_denominator"
    if matched_count == 0:
        return "no_matching_literature_residues"
    if jaccard is not None and jaccard < jaccard_threshold:
        return "jaccard_below_threshold"
    return None


def _max_metric(
    metrics: list[EvidenceGeometryMetric],
    key: str,
) -> tuple[float | None, str | None]:
    values = [
        (getattr(metric, key), metric.pocket_id)
        for metric in metrics
        if getattr(metric, key) is not None
    ]
    if not values:
        return None, None
    return max(values, key=lambda item: (item[0], item[1]))


def _matching_subgroup_count(metrics: list[EvidenceGeometryMetric], subgroup: str) -> int:
    return sum(
        1
        for metric in metrics
        if metric.evidence_subgroups[subgroup].matched_residues > 0
    )


def _csv_subgroup(metric: EvidenceGeometryMetric, subgroup: str) -> object:
    return _csv_optional(metric.evidence_subgroups[subgroup].recall)


def _csv_optional(value: object | None) -> object:
    return "" if value is None else value


def _bool(value: bool) -> str:
    return "true" if value else "false"


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
