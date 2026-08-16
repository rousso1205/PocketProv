"""Explainable publication ranking for isolated case-study pockets.

This layer consumes fixed geometry descriptors and evidence-correspondence
metrics, then delegates score construction to the production baseline ranking
scorer. It does not run Fpocket, alter matching, generate grids, or consult
retrospective ligand validation metadata.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.config import AppSettings
from pocket_platform.ranking.descriptor_normalization import normalize_fpocket_descriptors
from pocket_platform.ranking.scorer import RankingScorer, ScoringInput
from pocket_platform.schemas.common import FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import FpocketCandidate, FpocketDescriptorSet
from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig
from pocket_platform.validation.case_study_fpocket import PublicationFpocketCandidate
from pocket_platform.validation.case_study_matching import EvidenceGeometryMetric

ScoreLabel = Literal["score_not_probability"]

TABLE_COLUMNS = [
    "pocket_id",
    "fpocket_native_rank",
    "geometry_score",
    "fpocket_score",
    "druggability_score",
    "recall",
    "precision",
    "jaccard",
    "f1",
    "matched_article_count",
    "rankable",
    "accepted",
    "rejection_reason",
    "production_ranking_score",
    "ranking_score_label",
    "final_rank",
    "selected",
]


class CaseStudyRankingError(RuntimeError):
    """Raised when isolated publication ranking cannot run."""


class RankingComponentExport(BaseModel):
    """Publication-facing ranking component audit."""

    component_name: str
    raw_value: float | None = None
    normalized_value: float | None = Field(default=None, ge=0.0, le=1.0)
    weight: float | None = Field(default=None, ge=0.0)
    contribution: float | None = Field(default=None, ge=0.0)
    contribution_unavailable: str | None = None
    used_in_ranking: bool


class RankingTableRow(BaseModel):
    """One candidate row in the publication ranking table."""

    pocket_id: str
    fpocket_native_rank: int = Field(ge=1)
    geometry_score: float | None = None
    fpocket_score: float | None = None
    druggability_score: float | None = None
    recall: float | None = Field(default=None, ge=0.0, le=1.0)
    precision: float | None = Field(default=None, ge=0.0, le=1.0)
    jaccard: float | None = Field(default=None, ge=0.0, le=1.0)
    f1: float | None = Field(default=None, ge=0.0, le=1.0)
    matched_article_count: int = Field(ge=0)
    rankable: bool
    accepted: bool
    rejection_reason: str | None = None
    production_ranking_score: float | None = Field(default=None, ge=0.0, le=1.0)
    ranking_score_label: ScoreLabel = "score_not_probability"
    final_rank: int | None = Field(default=None, ge=1)
    selected: bool
    ranking_components: list[RankingComponentExport] = Field(default_factory=list)
    production_explanation: str
    descriptive_metric_names: list[str] = Field(default_factory=list)


class PolicyVariantExport(BaseModel):
    """Configured or unavailable policy variant record."""

    policy_name: str
    status: str
    eligible_candidate_count: int | None = None
    selected_candidate_id: str | None = None
    selected_same_as_production: bool | None = None
    reason: str | None = None


class RankingExplanationExport(BaseModel):
    """Human-readable deterministic ranking explanations."""

    selected_pocket_explanation: str
    geometry_only_best_explanation: str
    strongest_evidence_overlap_explanation: str
    metric_selection_disagreements: list[str] = Field(default_factory=list)


class RankingSummary(BaseModel):
    """Aggregate publication ranking summary."""

    target_id: str
    generated_at: str
    total_candidates: int = Field(ge=0)
    rankable_candidates: int = Field(ge=0)
    accepted_candidates: int = Field(ge=0)
    selected_pocket_id: str | None = None
    selected_pocket_kind: Literal["unmerged"] | None = None
    selected_final_rank: int | None = Field(default=None, ge=1)
    selected_ranking_score: float | None = Field(default=None, ge=0.0, le=1.0)
    ranking_score_label: ScoreLabel = "score_not_probability"
    selection_reason: str
    geometry_only_best_candidate: str | None = None
    max_recall_candidate: str | None = None
    max_jaccard_candidate: str | None = None
    max_f1_candidate: str | None = None
    production_selected_candidate: str | None = None
    geometry_vs_production_agreement: bool | None = None
    recall_vs_production_agreement: bool | None = None
    jaccard_vs_production_agreement: bool | None = None
    f1_vs_production_agreement: bool | None = None
    policy_variants: list[PolicyVariantExport] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CaseStudyRankingRunResult(BaseModel):
    """Complete isolated publication ranking result."""

    case_study_root: Path
    ranking_root: Path
    table: list[RankingTableRow]
    summary: RankingSummary
    explanation: RankingExplanationExport


def run_case_study_explainable_ranking(
    *,
    config_path: Path,
    settings: AppSettings | None = None,
    generated_at: str | None = None,
    overwrite: bool = False,
) -> CaseStudyRankingRunResult:
    """Score fixed case-study candidates with the production ranking scorer."""

    config = _load_config(config_path)
    case_root = config_path.parent
    ranking_root = case_root / "ranking"
    _prepare_ranking_root(ranking_root, overwrite)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    resolved_settings = settings or AppSettings()
    candidates = _load_candidates(case_root)
    metrics = _load_metrics(case_root)
    table = _rank_candidates(
        candidates=candidates,
        metrics=metrics,
        settings=resolved_settings,
    )
    summary = _summary(config=config, table=table, generated_at=timestamp)
    explanation = _explanation(table, summary)
    _write_outputs(ranking_root, table, summary, explanation)
    return CaseStudyRankingRunResult(
        case_study_root=case_root,
        ranking_root=ranking_root,
        table=table,
        summary=summary,
        explanation=explanation,
    )


def _rank_candidates(
    *,
    candidates: list[PublicationFpocketCandidate],
    metrics: list[EvidenceGeometryMetric],
    settings: AppSettings,
) -> list[RankingTableRow]:
    candidates_by_id = {candidate.pocket_id: candidate for candidate in candidates}
    metrics_by_id = {metric.pocket_id: metric for metric in metrics}
    missing_metrics = sorted(set(candidates_by_id) - set(metrics_by_id))
    if missing_metrics:
        raise CaseStudyRankingError(
            "ranking requires evidence geometry metrics for every candidate: "
            + ", ".join(missing_metrics)
        )
    locked_candidates = [_locked_candidate(candidate) for candidate in candidates]
    normalization = normalize_fpocket_descriptors(locked_candidates)
    normalized_by_id = {
        candidate.candidate_id: {
            "score": normalization.normalized_value(candidate.candidate_id, "score"),
            "druggability_score": normalization.normalized_value(
                candidate.candidate_id,
                "druggability_score",
            ),
        }
        for candidate in locked_candidates
    }
    scoring_inputs = [
        ScoringInput(
            pocket_id=candidate.pocket_id,
            pocket_kind="unmerged",
            literature_recall=metrics_by_id[candidate.pocket_id].recall,
            candidate_precision=metrics_by_id[candidate.pocket_id].precision,
            jaccard_similarity=metrics_by_id[candidate.pocket_id].jaccard,
            mapping_quality=None,
            evidence_completeness=None,
            fpocket_score=normalized_by_id[candidate.pocket_id]["score"],
            druggability_score=normalized_by_id[candidate.pocket_id]["druggability_score"],
            fpocket_descriptors_incomplete=normalization.candidate_has_missing_descriptors(
                candidate.pocket_id
            ),
            provenance=f"publication:{candidate.pocket_id}:evidence_geometry",
        )
        for candidate in candidates
    ]
    scored = {
        item.pocket_id: item
        for item in RankingScorer(settings.ranking).score_inputs(scoring_inputs).ranked_pockets
    }
    eligible_order = [
        item
        for item in sorted(
            scored.values(),
            key=lambda ranked: (-ranked.ranking_score, ranked.pocket_kind, ranked.pocket_id),
        )
        if metrics_by_id[item.pocket_id].rankable
    ]
    eligible_rank = {item.pocket_id: index + 1 for index, item in enumerate(eligible_order)}
    selected_id = eligible_order[0].pocket_id if eligible_order else None
    rows = []
    for candidate in sorted(candidates, key=lambda item: item.native_fpocket_rank):
        metric = metrics_by_id[candidate.pocket_id]
        ranked = scored[candidate.pocket_id]
        rows.append(
            RankingTableRow(
                pocket_id=candidate.pocket_id,
                fpocket_native_rank=candidate.native_fpocket_rank,
                geometry_score=candidate.fpocket_score,
                fpocket_score=candidate.fpocket_score,
                druggability_score=candidate.druggability_score,
                recall=metric.recall,
                precision=metric.precision,
                jaccard=metric.jaccard,
                f1=metric.f1,
                matched_article_count=metric.matched_article_count,
                rankable=metric.rankable,
                accepted=metric.accepted,
                rejection_reason=metric.rejection_reason,
                production_ranking_score=ranked.ranking_score,
                ranking_score_label=ranked.score_label,
                final_rank=eligible_rank.get(candidate.pocket_id),
                selected=candidate.pocket_id == selected_id,
                ranking_components=[
                    _component_export(component.name, component)
                    for component in ranked.components
                ]
                + _descriptive_components(metric),
                production_explanation=ranked.explanation,
                descriptive_metric_names=[
                    "f1",
                    "matched_article_count",
                    "primary_experimental_recall",
                    "crystallographic_recall",
                    "mutagenesis_recall",
                    "ligand_contact_recall",
                ],
            )
        )
    return rows


def _component_export(name: str, component: Any) -> RankingComponentExport:
    return RankingComponentExport(
        component_name=name,
        raw_value=component.raw_value,
        normalized_value=component.raw_value if component.is_available else None,
        weight=component.applied_weight,
        contribution=component.normalized_contribution if component.is_available else None,
        contribution_unavailable=None if component.is_available else component.exclusion_reason,
        used_in_ranking=component.is_available,
    )


def _descriptive_components(metric: EvidenceGeometryMetric) -> list[RankingComponentExport]:
    values = {
        "f1": metric.f1,
        "matched_article_count": float(metric.matched_article_count),
        "primary_experimental_recall": metric.evidence_subgroups[
            "primary_experimental"
        ].recall,
        "crystallographic_recall": metric.evidence_subgroups["crystallographic"].recall,
        "mutagenesis_recall": metric.evidence_subgroups["mutagenesis"].recall,
        "ligand_contact_recall": metric.evidence_subgroups["ligand_contact"].recall,
    }
    return [
        RankingComponentExport(
            component_name=name,
            raw_value=value,
            normalized_value=None,
            weight=None,
            contribution=None,
            contribution_unavailable="descriptive_metric_not_used_by_production_scorer",
            used_in_ranking=False,
        )
        for name, value in values.items()
    ]


def _summary(
    *,
    config: PublicationCaseStudyConfig,
    table: list[RankingTableRow],
    generated_at: str,
) -> RankingSummary:
    selected = next((row for row in table if row.selected), None)
    geometry_best = min(
        table,
        key=lambda row: (row.fpocket_native_rank, row.pocket_id),
        default=None,
    )
    recall_best = _max_row(table, "recall")
    jaccard_best = _max_row(table, "jaccard")
    f1_best = _max_row(table, "f1")
    selected_id = selected.pocket_id if selected else None
    return RankingSummary(
        target_id=config.case_study_id,
        generated_at=generated_at,
        total_candidates=len(table),
        rankable_candidates=sum(1 for row in table if row.rankable),
        accepted_candidates=sum(1 for row in table if row.accepted),
        selected_pocket_id=selected_id,
        selected_pocket_kind="unmerged" if selected else None,
        selected_final_rank=selected.final_rank if selected else None,
        selected_ranking_score=selected.production_ranking_score if selected else None,
        selection_reason=_selection_reason(selected),
        geometry_only_best_candidate=geometry_best.pocket_id if geometry_best else None,
        max_recall_candidate=recall_best.pocket_id if recall_best else None,
        max_jaccard_candidate=jaccard_best.pocket_id if jaccard_best else None,
        max_f1_candidate=f1_best.pocket_id if f1_best else None,
        production_selected_candidate=selected_id,
        geometry_vs_production_agreement=_agreement(geometry_best, selected_id),
        recall_vs_production_agreement=_agreement(recall_best, selected_id),
        jaccard_vs_production_agreement=_agreement(jaccard_best, selected_id),
        f1_vs_production_agreement=_agreement(f1_best, selected_id),
        policy_variants=[
            PolicyVariantExport(
                policy_name="production_rankable_policy",
                status="evaluated",
                eligible_candidate_count=sum(1 for row in table if row.rankable),
                selected_candidate_id=selected_id,
                selected_same_as_production=True if selected_id else None,
            ),
            PolicyVariantExport(
                policy_name="baseline_hard_threshold",
                status="not_configured_for_case_study",
                reason="benchmark policy thresholds are not production ranking inputs",
            ),
            PolicyVariantExport(
                policy_name="recall_driven",
                status="not_configured_for_case_study",
                reason="benchmark policy thresholds are not production ranking inputs",
            ),
            PolicyVariantExport(
                policy_name="mmef",
                status="not_configured_for_case_study",
                reason="benchmark policy thresholds are not production ranking inputs",
            ),
        ],
        warnings=[],
    )


def _explanation(
    table: list[RankingTableRow],
    summary: RankingSummary,
) -> RankingExplanationExport:
    selected = next((row for row in table if row.selected), None)
    geometry = next(
        (row for row in table if row.pocket_id == summary.geometry_only_best_candidate),
        None,
    )
    strongest = _max_row(table, "recall")
    disagreements = _disagreements(summary)
    return RankingExplanationExport(
        selected_pocket_explanation=(
            _selected_explanation(selected)
            if selected
            else "No candidate was selected because no rankable candidate was available."
        ),
        geometry_only_best_explanation=_geometry_explanation(geometry, selected),
        strongest_evidence_overlap_explanation=_strongest_explanation(strongest, selected),
        metric_selection_disagreements=disagreements,
    )


def _locked_candidate(candidate: PublicationFpocketCandidate) -> FpocketCandidate:
    missing_reasons = {
        name: "descriptor unavailable in publication Fpocket export"
        for name, value in {
            "score": candidate.fpocket_score,
            "druggability_score": candidate.druggability_score,
            "volume": candidate.volume,
            "alpha_sphere_count": candidate.alpha_sphere_count,
            "mean_alpha_sphere_radius": candidate.mean_alpha_sphere_radius,
        }.items()
        if value is None
    }
    return FpocketCandidate(
        candidate_id=candidate.pocket_id,
        descriptors=FpocketDescriptorSet(
            score=candidate.fpocket_score,
            druggability_score=candidate.druggability_score,
            volume=candidate.volume,
            alpha_sphere_count=candidate.alpha_sphere_count,
            mean_alpha_sphere_radius=candidate.mean_alpha_sphere_radius,
            descriptor_source_artifact_id=f"publication:{candidate.pocket_id}:fpocket",
            missing_descriptor_reasons=missing_reasons,
        ),
        residues=[
            ResidueIdentity(
                chain_id=residue.chain_id,
                residue_name=residue.residue_name,
                residue_number=residue.residue_number,
                insertion_code=residue.insertion_code,
            )
            for residue in candidate.pocket_residues
        ],
        alpha_spheres=[],
        pocket_atom_file=FileArtifact(
            path=Path("fpocket") / f"{candidate.pocket_id}_atm.pdb",
            artifact_type="fpocket_pocket_atoms",
            provenance="publication case-study descriptor normalization",
            artifact_id=f"publication:{candidate.pocket_id}:atoms",
        ),
    )


def _load_candidates(case_root: Path) -> list[PublicationFpocketCandidate]:
    path = case_root / "fpocket" / "fpocket_candidates.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyRankingError("could not load fpocket_candidates.json") from error
    raw = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyRankingError("fpocket_candidates.json must contain candidates")
    return [PublicationFpocketCandidate.model_validate(item) for item in raw]


def _load_metrics(case_root: Path) -> list[EvidenceGeometryMetric]:
    path = case_root / "matching" / "evidence_geometry_metrics.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyRankingError("could not load evidence_geometry_metrics.json") from error
    raw = payload.get("metrics") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyRankingError("evidence_geometry_metrics.json must contain metrics")
    return [EvidenceGeometryMetric.model_validate(item) for item in raw]


def _write_outputs(
    ranking_root: Path,
    table: list[RankingTableRow],
    summary: RankingSummary,
    explanation: RankingExplanationExport,
) -> None:
    _write_json(ranking_root / "ranking_table.json", {"ranking_table": table})
    _write_table_csv(ranking_root / "ranking_table.csv", table)
    _write_json(ranking_root / "ranking_explanation.json", explanation)
    _write_json(ranking_root / "ranking_summary.json", summary)


def _write_table_csv(path: Path, table: list[RankingTableRow]) -> None:
    rows = [
        {
            "pocket_id": row.pocket_id,
            "fpocket_native_rank": row.fpocket_native_rank,
            "geometry_score": _csv_optional(row.geometry_score),
            "fpocket_score": _csv_optional(row.fpocket_score),
            "druggability_score": _csv_optional(row.druggability_score),
            "recall": _csv_optional(row.recall),
            "precision": _csv_optional(row.precision),
            "jaccard": _csv_optional(row.jaccard),
            "f1": _csv_optional(row.f1),
            "matched_article_count": row.matched_article_count,
            "rankable": _bool(row.rankable),
            "accepted": _bool(row.accepted),
            "rejection_reason": row.rejection_reason or "",
            "production_ranking_score": _csv_optional(row.production_ranking_score),
            "ranking_score_label": row.ranking_score_label,
            "final_rank": _csv_optional(row.final_rank),
            "selected": _bool(row.selected),
        }
        for row in table
    ]
    _write_csv(path, TABLE_COLUMNS, rows)


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        msg = f"could not load case-study config: {path}"
        raise CaseStudyRankingError(msg) from error


def _prepare_ranking_root(ranking_root: Path, overwrite: bool) -> None:
    paths = [
        ranking_root / "ranking_table.json",
        ranking_root / "ranking_table.csv",
        ranking_root / "ranking_explanation.json",
        ranking_root / "ranking_summary.json",
    ]
    existing = [path for path in paths if path.exists()]
    if existing and not overwrite:
        raise CaseStudyRankingError("ranking outputs already exist")
    if overwrite:
        for path in existing:
            path.unlink()
    ranking_root.mkdir(parents=True, exist_ok=True)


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
        raise CaseStudyRankingError("refusing to write absolute paths")
    _atomic_write_text(path, text)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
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
            raise CaseStudyRankingError("refusing to write absolute paths")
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


def _selection_reason(selected: RankingTableRow | None) -> str:
    if selected is None:
        return "No candidate was selected because no candidate was rankable."
    return (
        f"{selected.pocket_id} was selected because it was rankable under the "
        "case-study production eligibility rule and had the highest production "
        f"ranking score among rankable candidates ({selected.production_ranking_score:.6f})."
    )


def _selected_explanation(selected: RankingTableRow) -> str:
    return (
        f"{selected.pocket_id} was selected with production ranking score "
        f"{selected.production_ranking_score:.6f} labelled {selected.ranking_score_label}; "
        f"recall={_format_optional(selected.recall)}, "
        f"precision={_format_optional(selected.precision)}, "
        f"jaccard={_format_optional(selected.jaccard)}, "
        f"rankable={selected.rankable}, accepted={selected.accepted}."
    )


def _geometry_explanation(
    geometry: RankingTableRow | None,
    selected: RankingTableRow | None,
) -> str:
    if geometry is None:
        return "No geometry-only candidate was available."
    relation = (
        "also selected by production ranking"
        if selected and geometry.pocket_id == selected.pocket_id
        else f"not selected; production selected {selected.pocket_id if selected else 'none'}"
    )
    return (
        f"{geometry.pocket_id} was the geometry-only best candidate by Fpocket "
        f"native rank {geometry.fpocket_native_rank} with Fpocket score "
        f"{_format_optional(geometry.fpocket_score)} and was {relation}."
    )


def _strongest_explanation(
    strongest: RankingTableRow | None,
    selected: RankingTableRow | None,
) -> str:
    if strongest is None:
        return "No evidence-overlap candidate was available."
    relation = (
        "matches the production-selected candidate"
        if selected and strongest.pocket_id == selected.pocket_id
        else f"differs from production-selected {selected.pocket_id if selected else 'none'}"
    )
    return (
        f"{strongest.pocket_id} had the strongest evidence-overlap recall "
        f"({_format_optional(strongest.recall)}) and {relation}."
    )


def _disagreements(summary: RankingSummary) -> list[str]:
    checks = {
        "geometry_only_best_candidate": summary.geometry_vs_production_agreement,
        "max_recall_candidate": summary.recall_vs_production_agreement,
        "max_jaccard_candidate": summary.jaccard_vs_production_agreement,
        "max_f1_candidate": summary.f1_vs_production_agreement,
    }
    return [name for name, agreement in checks.items() if agreement is False]


def _max_row(table: list[RankingTableRow], key: str) -> RankingTableRow | None:
    values = [row for row in table if getattr(row, key) is not None]
    if not values:
        return None
    return max(values, key=lambda row: (getattr(row, key), -row.fpocket_native_rank, row.pocket_id))


def _agreement(row: RankingTableRow | None, selected_id: str | None) -> bool | None:
    if row is None or selected_id is None:
        return None
    return row.pocket_id == selected_id


def _csv_optional(value: object | None) -> object:
    return "" if value is None else value


def _bool(value: bool) -> str:
    return "true" if value else "false"


def _format_optional(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:.6f}"


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
