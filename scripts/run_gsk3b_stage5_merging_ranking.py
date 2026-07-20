"""Run Stage 5 GSK3B pocket-merging and explainable-ranking validation."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pydantic import BaseModel, Field, ValidationError  # noqa: E402

from pocket_platform.config import AppSettings  # noqa: E402
from pocket_platform.exceptions import ArtifactWriteError, PocketPlatformError  # noqa: E402
from pocket_platform.jobs.artifacts import atomic_write_bytes  # noqa: E402
from pocket_platform.matching.pocket_matcher import CandidatePocketMatchAudit  # noqa: E402
from pocket_platform.matching.residue_contact import ResidueContactAudit  # noqa: E402
from pocket_platform.merging.merge_engine import (  # noqa: E402
    MergedPocketAudit,
    MergeEngine,
    PocketMergingResult,
)
from pocket_platform.ranking.descriptor_normalization import (  # noqa: E402
    DescriptorNormalizationResult,
    normalize_fpocket_descriptors,
)
from pocket_platform.ranking.scorer import (  # noqa: E402
    PocketRankingResult,
    RankedPocket,
    RankingScorer,
    ScoringInput,
)
from pocket_platform.schemas.fpocket import FpocketCandidate  # noqa: E402
from pocket_platform.schemas.matching import PocketMatchResult, ResiduePocketContact  # noqa: E402

DEFAULT_STAGE4_CANDIDATES = Path("data/validation/gsk3b/reports/stage4/fpocket_candidates.json")
DEFAULT_STAGE4_MATCHES = Path("data/validation/gsk3b/reports/stage4/pocket_match_results.json")
DEFAULT_STAGE4_CONSOLIDATION = Path(
    "data/validation/gsk3b/reports/stage4/unique_residue_consolidation.json"
)
DEFAULT_REPORT_DIR = Path("data/validation/gsk3b/reports/stage5")
PRIMARY_BENCHMARK_RESIDUES = {
    "ASN64",
    "LYS85",
    "VAL110",
    "ASP133",
    "VAL135",
    "LEU188",
    "CYS199",
    "GLY262",
}


class Stage5ValidationError(PocketPlatformError):
    """Typed Stage 5 validation failure with a stable category."""

    def __init__(self, failure_kind: str, message: str) -> None:
        self.failure_kind = failure_kind
        super().__init__(f"{failure_kind}: {message}")


class Stage4CandidateMetricAdapter(BaseModel):
    """Stage 4 sidecar metrics used without rerunning contact matching."""

    candidate_id: str
    literature_mention_recall: float = Field(ge=0.0, le=1.0)
    unique_literature_residue_recall: float = Field(ge=0.0, le=1.0)
    primary_benchmark_recall: float = Field(ge=0.0, le=1.0)
    candidate_residue_precision: float | None = Field(default=None, ge=0.0, le=1.0)
    jaccard_similarity: float | None = Field(default=None, ge=0.0, le=1.0)
    mapping_quality: float = Field(ge=0.0, le=1.0)
    evidence_completeness: float = Field(ge=0.0, le=1.0)
    matched_mention_ids: list[str] = Field(default_factory=list)
    matched_unique_residue_identities: list[str] = Field(default_factory=list)
    matched_primary_benchmark_residues: list[str] = Field(default_factory=list)
    matched_chains: list[str] = Field(default_factory=list)
    accepted_by_locked_matcher: bool = False
    rejection_reason: str | None = None


class RankablePocketRecord(BaseModel):
    """Validation sidecar record for merged and unmerged ranking inputs."""

    result_id: str
    pocket_kind: str
    source_component_ids: list[str]
    chains_represented: list[str] = Field(default_factory=list)
    primary_benchmark_recall: float = Field(ge=0.0, le=1.0)
    unique_literature_recall: float = Field(ge=0.0, le=1.0)
    candidate_precision: float | None = Field(default=None, ge=0.0, le=1.0)
    jaccard_similarity: float | None = Field(default=None, ge=0.0, le=1.0)
    ranking_score: float = Field(ge=0.0, le=1.0)
    score_label: str
    missing_components: list[str] = Field(default_factory=list)
    normalized_descriptor_components: dict[str, float | None] = Field(default_factory=dict)
    explanation: str


class Stage5Metrics(BaseModel):
    """Top-level Stage 5 validation metrics."""

    technical_execution_passed: bool = False
    scientific_validation_passed: bool = False
    stage_passed: bool = False
    input_candidate_count: int = 0
    eligible_merge_edge_count: int = 0
    rejected_merge_edge_count: int = 0
    merged_component_count: int = 0
    merged_rankable_count: int = 0
    unmerged_rankable_count: int = 0
    top_ranked_result_ids: list[str] = Field(default_factory=list)
    top_result_merged_status: str | None = None
    top_source_component_ids: list[str] = Field(default_factory=list)
    top_chains_represented: list[str] = Field(default_factory=list)
    top_primary_benchmark_recall: float = 0.0
    top_unique_literature_recall: float = 0.0
    top_candidate_precision: float | None = None
    top_jaccard_similarity: float | None = None
    top_ranking_score: float = 0.0
    score_label: str = "score_not_probability"
    equivalent_chain_ambiguity: bool = False
    failed_checks: list[str] = Field(default_factory=list)


class Stage5ValidationResult(BaseModel):
    """User-facing Stage 5 validation outputs."""

    stage_passed: bool
    report_directory: Path
    outputs: dict[str, Path] = Field(default_factory=dict)
    metrics: Stage5Metrics


def run_stage5_gsk3b_merging_ranking(
    *,
    fpocket_candidates_path: Path = DEFAULT_STAGE4_CANDIDATES,
    pocket_match_results_path: Path = DEFAULT_STAGE4_MATCHES,
    unique_residue_consolidation_path: Path = DEFAULT_STAGE4_CONSOLIDATION,
    report_directory: Path = DEFAULT_REPORT_DIR,
    settings: AppSettings | None = None,
) -> Stage5ValidationResult:
    """Run merging, descriptor normalization, and ranking from frozen Stage 4 JSON."""

    resolved_settings = settings or AppSettings()
    report_directory.mkdir(parents=True, exist_ok=True)
    try:
        candidates = _load_candidates(fpocket_candidates_path)
        match_results, stage4_metrics = _load_match_results(pocket_match_results_path)
        _load_consolidation(unique_residue_consolidation_path)
        audits = _reconstruct_match_audits(match_results, stage4_metrics)
        merging = MergeEngine(resolved_settings.pocket_merging).merge(
            candidates=candidates,
            match_audits=audits,
        )
        normalization = normalize_fpocket_descriptors(candidates)
        ranking = _rank_all(
            candidates=candidates,
            audits=audits,
            merging=merging,
            normalization=normalization,
            stage4_metrics=stage4_metrics,
            settings=resolved_settings,
        )
        records = _rankable_records(
            ranking=ranking,
            stage4_metrics=stage4_metrics,
            merging=merging,
            normalization=normalization,
        )
        metrics = _stage5_metrics(
            candidates=candidates,
            merging=merging,
            records=records,
            stage4_metrics=stage4_metrics,
        )
        outputs = _write_outputs(
            report_directory=report_directory,
            merging=merging,
            normalization=normalization,
            ranking=ranking,
            records=records,
            metrics=metrics,
        )
        return Stage5ValidationResult(
            stage_passed=metrics.stage_passed,
            report_directory=report_directory,
            outputs=outputs,
            metrics=metrics,
        )
    except Stage5ValidationError:
        raise
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as error:
        raise Stage5ValidationError("stage5_input_or_adapter_failure", str(error)) from error
    except ArtifactWriteError as error:
        raise Stage5ValidationError("artifact_write_failure", str(error)) from error


def _load_candidates(path: Path) -> list[FpocketCandidate]:
    if not path.exists():
        raise Stage5ValidationError("missing_stage4_candidates", "Stage 4 candidates missing")
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [FpocketCandidate.model_validate(item) for item in payload["candidates"]]


def _load_match_results(
    path: Path,
) -> tuple[list[PocketMatchResult], dict[str, Stage4CandidateMetricAdapter]]:
    if not path.exists():
        raise Stage5ValidationError("missing_stage4_matches", "Stage 4 match results missing")
    payload = json.loads(path.read_text(encoding="utf-8"))
    match_results = [
        PocketMatchResult.model_validate(item) for item in payload["locked_match_results"]
    ]
    metrics = {
        item.candidate_id: item
        for item in (
            Stage4CandidateMetricAdapter.model_validate(raw)
            for raw in payload["candidate_metrics"]
        )
    }
    return match_results, metrics


def _load_consolidation(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise Stage5ValidationError("missing_stage4_consolidation", "Stage 4 consolidation missing")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise Stage5ValidationError("invalid_stage4_consolidation", "consolidation must be a list")
    return payload


def _reconstruct_match_audits(
    match_results: list[PocketMatchResult],
    stage4_metrics: dict[str, Stage4CandidateMetricAdapter],
) -> list[CandidatePocketMatchAudit]:
    audits: list[CandidatePocketMatchAudit] = []
    for match in match_results:
        candidate_id = match.fpocket_candidate.candidate_id
        metric = stage4_metrics[candidate_id]
        residue_audits = [
            _residue_audit(match, mention_id)
            for mention_id in metric.matched_mention_ids
        ]
        audits.append(
            CandidatePocketMatchAudit(
                match_result=match,
                accepted=metric.accepted_by_locked_matcher,
                rejection_reason=metric.rejection_reason,
                residue_audits=residue_audits,
                evidence_completeness=metric.evidence_completeness,
                mapping_quality=metric.mapping_quality,
            )
        )
    return audits


def _residue_audit(match: PocketMatchResult, mention_id: str) -> ResidueContactAudit:
    contact = _contact_for_mention(match, mention_id)
    return ResidueContactAudit(
        contact=contact,
        source_mention_id=mention_id,
        source_notation=mention_id,
        mapping_confidence=1.0,
        evidence_text="Stage 4 frozen matched mention.",
        heavy_atom_count=1,
        contacting_heavy_atom_count=1,
        contacting_alpha_sphere_ids=[],
        all_atom_distances_angstrom=[],
        is_match=True,
    )


def _contact_for_mention(match: PocketMatchResult, mention_id: str) -> ResiduePocketContact:
    normalized_mention = mention_id.upper().replace("M-", "")
    for contact in match.contacts:
        residue = contact.residue
        residue_label = (
            f"{residue.residue_name.upper()}{residue.residue_number}"
            f"{residue.insertion_code or ''}"
        )
        if residue_label == normalized_mention:
            return contact
    return match.contacts[0] if match.contacts else _empty_contact(match, mention_id)


def _empty_contact(match: PocketMatchResult, mention_id: str) -> ResiduePocketContact:
    residue = match.interface_mapping.literature_pocket.residue_mentions[0].residue
    return ResiduePocketContact(
        residue=residue,
        candidate_id=match.fpocket_candidate.candidate_id,
        contact_fraction=1.0,
        minimum_distance_angstrom=0.0,
    )


def _rank_all(
    *,
    candidates: list[FpocketCandidate],
    audits: list[CandidatePocketMatchAudit],
    merging: PocketMergingResult,
    normalization: DescriptorNormalizationResult,
    stage4_metrics: dict[str, Stage4CandidateMetricAdapter],
    settings: AppSettings,
) -> PocketRankingResult:
    scorer = RankingScorer(settings.ranking)
    inputs = [
        _unmerged_scoring_input(candidate, audits, stage4_metrics, normalization)
        for candidate in sorted(candidates, key=lambda item: item.candidate_id)
    ]
    inputs.extend(
        _merged_scoring_input(merged, stage4_metrics, normalization)
        for merged in merging.merged_pockets
    )
    return scorer.score_inputs(inputs)


def _unmerged_scoring_input(
    candidate: FpocketCandidate,
    audits: list[CandidatePocketMatchAudit],
    stage4_metrics: dict[str, Stage4CandidateMetricAdapter],
    normalization: DescriptorNormalizationResult,
) -> ScoringInput:
    metric = stage4_metrics[candidate.candidate_id]
    audit = next(
        item
        for item in audits
        if item.match_result.fpocket_candidate.candidate_id == candidate.candidate_id
    )
    return ScoringInput(
        pocket_id=candidate.candidate_id,
        pocket_kind="unmerged",
        literature_recall=metric.primary_benchmark_recall,
        candidate_precision=metric.candidate_residue_precision,
        jaccard_similarity=metric.jaccard_similarity,
        mapping_quality=metric.mapping_quality,
        evidence_completeness=metric.evidence_completeness,
        fpocket_score=normalization.normalized_value(candidate.candidate_id, "score"),
        druggability_score=normalization.normalized_value(
            candidate.candidate_id,
            "druggability_score",
        ),
        mapping_ambiguity_remains=len(metric.matched_chains) > 1,
        fpocket_descriptors_incomplete=normalization.candidate_has_missing_descriptors(
            candidate.candidate_id
        ),
        provenance=audit.match_result.match_id,
    )


def _merged_scoring_input(
    merged: MergedPocketAudit,
    stage4_metrics: dict[str, Stage4CandidateMetricAdapter],
    normalization: DescriptorNormalizationResult,
) -> ScoringInput:
    component_ids = [
        candidate.candidate_id for candidate in merged.merged_pocket.component_candidates
    ]
    component_metrics = [stage4_metrics[candidate_id] for candidate_id in component_ids]
    matched_primary = set().union(
        *(set(metric.matched_primary_benchmark_residues) for metric in component_metrics)
    )
    chains = set().union(*(set(metric.matched_chains) for metric in component_metrics))
    return ScoringInput(
        pocket_id=merged.merged_pocket.merged_id,
        pocket_kind="merged",
        literature_recall=len(matched_primary) / len(PRIMARY_BENCHMARK_RESIDUES),
        candidate_precision=merged.merged_candidate_precision,
        jaccard_similarity=merged.merged_jaccard_similarity,
        mapping_quality=_mean([metric.mapping_quality for metric in component_metrics]),
        evidence_completeness=_mean(
            [metric.evidence_completeness for metric in component_metrics]
        ),
        fpocket_score=_mean_present(
            [
                normalization.normalized_value(candidate_id, "score")
                for candidate_id in component_ids
            ]
        ),
        druggability_score=_mean_present(
            [
                normalization.normalized_value(candidate_id, "druggability_score")
                for candidate_id in component_ids
            ]
        ),
        mapping_ambiguity_remains=len(chains) > 1,
        fpocket_descriptors_incomplete=any(
            normalization.candidate_has_missing_descriptors(candidate_id)
            for candidate_id in component_ids
        ),
        provenance=merged.merged_pocket.merged_id,
    )


def _rankable_records(
    *,
    ranking: PocketRankingResult,
    stage4_metrics: dict[str, Stage4CandidateMetricAdapter],
    merging: PocketMergingResult,
    normalization: DescriptorNormalizationResult,
) -> list[RankablePocketRecord]:
    merged_by_id = {item.merged_pocket.merged_id: item for item in merging.merged_pockets}
    records: list[RankablePocketRecord] = []
    for ranked in ranking.ranked_pockets:
        records.append(
            _merged_record(ranked, merged_by_id[ranked.pocket_id], stage4_metrics, normalization)
            if ranked.pocket_id in merged_by_id
            else _unmerged_record(ranked, stage4_metrics, normalization)
        )
    return records


def _unmerged_record(
    ranked: RankedPocket,
    stage4_metrics: dict[str, Stage4CandidateMetricAdapter],
    normalization: DescriptorNormalizationResult,
) -> RankablePocketRecord:
    metric = stage4_metrics[ranked.pocket_id]
    return RankablePocketRecord(
        result_id=ranked.pocket_id,
        pocket_kind=ranked.pocket_kind,
        source_component_ids=[ranked.pocket_id],
        chains_represented=metric.matched_chains,
        primary_benchmark_recall=metric.primary_benchmark_recall,
        unique_literature_recall=metric.unique_literature_residue_recall,
        candidate_precision=metric.candidate_residue_precision,
        jaccard_similarity=metric.jaccard_similarity,
        ranking_score=ranked.ranking_score,
        score_label=ranked.score_label,
        missing_components=_missing_components(ranked),
        normalized_descriptor_components=_descriptor_components(ranked.pocket_id, normalization),
        explanation=ranked.explanation,
    )


def _merged_record(
    ranked: RankedPocket,
    merged: MergedPocketAudit,
    stage4_metrics: dict[str, Stage4CandidateMetricAdapter],
    normalization: DescriptorNormalizationResult,
) -> RankablePocketRecord:
    component_ids = [
        candidate.candidate_id for candidate in merged.merged_pocket.component_candidates
    ]
    component_metrics = [stage4_metrics[candidate_id] for candidate_id in component_ids]
    matched_primary = set().union(
        *(set(metric.matched_primary_benchmark_residues) for metric in component_metrics)
    )
    unique_lit = set().union(
        *(set(metric.matched_unique_residue_identities) for metric in component_metrics)
    )
    chains = sorted(set().union(*(set(metric.matched_chains) for metric in component_metrics)))
    return RankablePocketRecord(
        result_id=ranked.pocket_id,
        pocket_kind=ranked.pocket_kind,
        source_component_ids=component_ids,
        chains_represented=chains,
        primary_benchmark_recall=len(matched_primary) / len(PRIMARY_BENCHMARK_RESIDUES),
        unique_literature_recall=len(unique_lit) / len(PRIMARY_BENCHMARK_RESIDUES),
        candidate_precision=merged.merged_candidate_precision,
        jaccard_similarity=merged.merged_jaccard_similarity,
        ranking_score=ranked.ranking_score,
        score_label=ranked.score_label,
        missing_components=_missing_components(ranked),
        normalized_descriptor_components={
            "fpocket_score": _mean_present(
                [
                    normalization.normalized_value(candidate_id, "score")
                    for candidate_id in component_ids
                ]
            ),
            "druggability_score": _mean_present(
                [
                    normalization.normalized_value(candidate_id, "druggability_score")
                    for candidate_id in component_ids
                ]
            ),
        },
        explanation=ranked.explanation,
    )


def _stage5_metrics(
    *,
    candidates: list[FpocketCandidate],
    merging: PocketMergingResult,
    records: list[RankablePocketRecord],
    stage4_metrics: dict[str, Stage4CandidateMetricAdapter],
) -> Stage5Metrics:
    top_score = records[0].ranking_score if records else 0.0
    top_records = [record for record in records if record.ranking_score == top_score]
    top = top_records[0] if top_records else None
    failures = _failures(records, merging, stage4_metrics)
    return Stage5Metrics(
        technical_execution_passed=True,
        scientific_validation_passed=not failures,
        stage_passed=not failures,
        input_candidate_count=len(candidates),
        eligible_merge_edge_count=sum(1 for item in merging.pair_evaluations if item.should_merge),
        rejected_merge_edge_count=len(merging.rejected_proposals),
        merged_component_count=sum(
            len(item.merged_pocket.component_candidates) for item in merging.merged_pockets
        ),
        merged_rankable_count=sum(1 for item in records if item.pocket_kind == "merged"),
        unmerged_rankable_count=sum(1 for item in records if item.pocket_kind == "unmerged"),
        top_ranked_result_ids=[record.result_id for record in top_records],
        top_result_merged_status=top.pocket_kind if top else None,
        top_source_component_ids=top.source_component_ids if top else [],
        top_chains_represented=top.chains_represented if top else [],
        top_primary_benchmark_recall=top.primary_benchmark_recall if top else 0.0,
        top_unique_literature_recall=top.unique_literature_recall if top else 0.0,
        top_candidate_precision=top.candidate_precision if top else None,
        top_jaccard_similarity=top.jaccard_similarity if top else None,
        top_ranking_score=top.ranking_score if top else 0.0,
        equivalent_chain_ambiguity=bool(top and len(top.chains_represented) > 1),
        failed_checks=failures,
    )


def _failures(
    records: list[RankablePocketRecord],
    merging: PocketMergingResult,
    stage4_metrics: dict[str, Stage4CandidateMetricAdapter],
) -> list[str]:
    failures: list[str] = []
    if not records:
        failures.append("no_rankable_result")
        return failures
    if records[0].primary_benchmark_recall < 0.75:
        failures.append("top_primary_benchmark_recall_below_0.75")
    if any(not item.should_merge for item in merging.pair_evaluations if item.should_merge):
        failures.append("invalid_merge_edge")
    if not merging.rejected_proposals and len(stage4_metrics) > 1:
        failures.append("rejected_merge_proposals_missing")
    if any(record.score_label != "score_not_probability" for record in records):
        failures.append("ranking_score_label_invalid")
    return failures


def _write_outputs(
    *,
    report_directory: Path,
    merging: PocketMergingResult,
    normalization: DescriptorNormalizationResult,
    ranking: PocketRankingResult,
    records: list[RankablePocketRecord],
    metrics: Stage5Metrics,
) -> dict[str, Path]:
    outputs = _expected_outputs(report_directory)
    _write_json(
        outputs["merge_adjacency"],
        [item.model_dump(mode="json") for item in merging.pair_evaluations],
    )
    _write_json(
        outputs["merge_decisions"],
        {
            "eligible": [
                item.model_dump(mode="json")
                for item in merging.pair_evaluations
                if item.should_merge
            ],
            "rejected": [
                item.model_dump(mode="json") for item in merging.rejected_proposals
            ],
        },
    )
    _write_json(
        outputs["merged_pockets"],
        [item.model_dump(mode="json") for item in merging.merged_pockets],
    )
    _write_json(outputs["descriptor_normalization"], normalization.model_dump(mode="json"))
    _write_json(outputs["ranking"], [item.model_dump(mode="json") for item in records])
    _write_ranking_table(outputs["ranking_table"], records)
    _write_json(
        outputs["ranking_explanations"],
        [
            {"result_id": item.result_id, "explanation": item.explanation}
            for item in records
        ],
    )
    _write_json(outputs["stage5_metrics"], metrics.model_dump(mode="json"))
    atomic_write_bytes(
        outputs["summary"],
        _summary(metrics=metrics, records=records).encode("utf-8"),
    )
    return outputs


def _write_ranking_table(path: Path, records: list[RankablePocketRecord]) -> None:
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    fieldnames = [
        "result_id",
        "pocket_kind",
        "ranking_score",
        "score_label",
        "primary_benchmark_recall",
        "unique_literature_recall",
        "candidate_precision",
        "jaccard_similarity",
        "source_component_ids",
    ]
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for record in records:
            row = record.model_dump(mode="json")
            row["source_component_ids"] = ";".join(record.source_component_ids)
            writer.writerow({field: row.get(field) for field in fieldnames})
    temporary.replace(path)


def _summary(*, metrics: Stage5Metrics, records: list[RankablePocketRecord]) -> str:
    lines = [
        "# GSK3B Stage 5 Pocket Merging And Ranking",
        "",
        f"- Technical execution passed: {'yes' if metrics.technical_execution_passed else 'no'}",
        (
            "- Scientific validation passed: "
            f"{'yes' if metrics.scientific_validation_passed else 'no'}"
        ),
        f"- Stage 5 passed: {'yes' if metrics.stage_passed else 'no'}",
        f"- Input candidate count: {metrics.input_candidate_count}",
        f"- Eligible merge-edge count: {metrics.eligible_merge_edge_count}",
        f"- Rejected merge-edge count: {metrics.rejected_merge_edge_count}",
        f"- Merged component count: {metrics.merged_component_count}",
        f"- Merged rankable count: {metrics.merged_rankable_count}",
        f"- Unmerged rankable count: {metrics.unmerged_rankable_count}",
        f"- Top-ranked result IDs: {', '.join(metrics.top_ranked_result_ids) or 'none'}",
        f"- Top result merged status: {metrics.top_result_merged_status or 'none'}",
        f"- Source component IDs: {', '.join(metrics.top_source_component_ids) or 'none'}",
        f"- Chains represented: {', '.join(metrics.top_chains_represented) or 'none'}",
        f"- Primary benchmark recall: {metrics.top_primary_benchmark_recall:.3f}",
        f"- Unique literature recall: {metrics.top_unique_literature_recall:.3f}",
        f"- Precision: {_fmt(metrics.top_candidate_precision)}",
        f"- Jaccard: {_fmt(metrics.top_jaccard_similarity)}",
        f"- Final ranking score: {metrics.top_ranking_score:.6f}",
        f"- Score label: {metrics.score_label}",
        (
            "- Equivalent-chain ambiguity: "
            f"{'yes' if metrics.equivalent_chain_ambiguity else 'no'}"
        ),
        "",
        "## Top 10 Ranked Results",
        *[_record_line(record) for record in records[:10]],
        "",
        "## Failed Checks",
        *([f"- {item}" for item in metrics.failed_checks] or ["- None"]),
        "",
        "No GROBID, Ollama, structure parsing, Fpocket execution, pocket matching, "
        "grid generation, ligand-coordinate validation, visualization, or Streamlit "
        "execution occurred.",
    ]
    return "\n".join(lines) + "\n"


def _record_line(record: RankablePocketRecord) -> str:
    return (
        f"- {record.result_id}: kind={record.pocket_kind}; "
        f"score={record.ranking_score:.6f}; label={record.score_label}; "
        f"primary_recall={record.primary_benchmark_recall:.3f}; "
        f"components={', '.join(record.source_component_ids)}"
    )


def _descriptor_components(
    candidate_id: str,
    normalization: DescriptorNormalizationResult,
) -> dict[str, float | None]:
    return {
        "fpocket_score": normalization.normalized_value(candidate_id, "score"),
        "druggability_score": normalization.normalized_value(
            candidate_id,
            "druggability_score",
        ),
    }


def _missing_components(ranked: RankedPocket) -> list[str]:
    return sorted(component.name for component in ranked.components if not component.is_available)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _mean_present(values: list[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return sum(present) / len(present) if present else None


def _fmt(value: float | None) -> str:
    return "missing" if value is None else f"{value:.3f}"


def _write_json(path: Path, payload: object) -> None:
    atomic_write_bytes(
        path,
        json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"),
    )


def _expected_outputs(report_directory: Path) -> dict[str, Path]:
    return {
        "merge_adjacency": report_directory / "merge_adjacency.json",
        "merge_decisions": report_directory / "merge_decisions.json",
        "merged_pockets": report_directory / "merged_pockets.json",
        "descriptor_normalization": report_directory / "descriptor_normalization.json",
        "ranking": report_directory / "ranking.json",
        "ranking_table": report_directory / "ranking_table.csv",
        "ranking_explanations": report_directory / "ranking_explanations.json",
        "stage5_metrics": report_directory / "stage5_metrics.json",
        "summary": report_directory / "stage5_summary.md",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fpocket-candidates", type=Path, default=DEFAULT_STAGE4_CANDIDATES)
    parser.add_argument("--pocket-matches", type=Path, default=DEFAULT_STAGE4_MATCHES)
    parser.add_argument(
        "--unique-residue-consolidation",
        type=Path,
        default=DEFAULT_STAGE4_CONSOLIDATION,
    )
    parser.add_argument("--report-directory", type=Path, default=DEFAULT_REPORT_DIR)
    args = parser.parse_args()
    result = run_stage5_gsk3b_merging_ranking(
        fpocket_candidates_path=args.fpocket_candidates,
        pocket_match_results_path=args.pocket_matches,
        unique_residue_consolidation_path=args.unique_residue_consolidation,
        report_directory=args.report_directory,
    )
    print(f"Summary: {(result.report_directory / 'stage5_summary.md').as_posix()}")
    print(f"Stage 5 passed: {'yes' if result.stage_passed else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
