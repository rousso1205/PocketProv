"""Stage 9c benchmark-only policy comparison runner."""

from __future__ import annotations

import csv
import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pocket_platform.evaluation.benchmark_models import (
    AdapterFailureRecord,
    BenchmarkPolicySummary,
    BenchmarkRunAudit,
    BenchmarkRunManifest,
    BenchmarkRunResult,
    BenchmarkStatus,
    BenchmarkTargetDefinition,
    CandidatePolicyComparisonRecord,
    ClassPolicySummary,
    NormalizedEvidenceDocument,
    TargetPolicySummary,
)
from pocket_platform.evaluation.evidence_adapter import (
    EvidenceAdaptationError,
    EvidenceAdapterError,
    adapt_target_evidence,
    load_normalized_evidence,
)
from pocket_platform.evaluation.models import (
    PolicyComparison,
    PolicyDecision,
    PolicyName,
    RawMatchEvidence,
)
from pocket_platform.evaluation.policy import compare_policies
from pocket_platform.evaluation.reporting import benchmark_summary_markdown

CANDIDATE_CSV_FIELDS = [
    "target_id",
    "target_class",
    "candidate_id",
    "literature_pocket_id",
    "valid_contact_count",
    "unique_recall",
    "precision",
    "jaccard",
    "mapping_provenance_complete",
    "evidence_provenance_complete",
    "fatal_ambiguity",
    "baseline_state",
    "baseline_eligible",
    "baseline_strict",
    "recall_state",
    "recall_eligible",
    "recall_strict",
    "mmef_state",
    "mmef_eligible",
    "mmef_strict",
    "policies_agree",
    "disagreement_summary",
]

TARGET_CSV_FIELDS = [
    "target_id",
    "target_name",
    "target_class",
    "total_candidates",
    "contact_bearing_candidate_count",
    "baseline_eligible_count",
    "recall_eligible_count",
    "mmef_eligible_count",
    "baseline_strict_count",
    "recall_strict_count",
    "mmef_strict_count",
    "policy_agreement_count",
    "policy_disagreement_count",
    "indeterminate_count",
    "failed_adapter_count",
]


class BenchmarkRunnerError(RuntimeError):
    """Raised when a Stage 9c benchmark cannot complete technically."""


class OutputExistsError(BenchmarkRunnerError):
    """Raised when an output directory exists and overwrite is disabled."""


def load_manifest(path: Path) -> BenchmarkRunManifest:
    """Load a benchmark manifest from JSON."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise BenchmarkRunnerError(f"could not read manifest: {error}") from error
    except json.JSONDecodeError as error:
        raise BenchmarkRunnerError(f"manifest is not valid JSON: {error}") from error
    try:
        return BenchmarkRunManifest.model_validate(payload)
    except ValidationError as error:
        raise BenchmarkRunnerError(f"manifest validation failed: {error}") from error


def run_policy_benchmark(
    *,
    manifest_path: Path,
    output_root: Path,
    benchmark_id: str | None = None,
    overwrite: bool = False,
    target_id: str | None = None,
    target_class: str | None = None,
    benchmark_split: str | None = None,
    strict_adapter_mode: bool = False,
    dry_run: bool = False,
) -> BenchmarkRunResult:
    """Run a deterministic benchmark-only policy comparison."""

    manifest = load_manifest(manifest_path)
    resolved_benchmark_id = benchmark_id or manifest.benchmark_id
    targets = _filtered_targets(manifest, target_id, target_class, benchmark_split)
    output_directory = output_root / resolved_benchmark_id
    if dry_run:
        _validate_evidence_paths(manifest_path.parent, targets)
        return BenchmarkRunResult(
            benchmark_id=resolved_benchmark_id,
            output_directory=output_directory,
            dry_run=True,
            technical_success=True,
            scientific_interpretation_ready=bool(targets),
            planned_targets=targets,
        )
    if output_directory.exists() and not overwrite:
        raise OutputExistsError(f"output directory already exists: {output_directory}")
    output_directory.mkdir(parents=True, exist_ok=True)

    records: list[CandidatePolicyComparisonRecord] = []
    failures: list[AdapterFailureRecord] = []
    target_summaries: list[TargetPolicySummary] = []
    for target in targets:
        evidence_file = manifest_path.parent / target.evidence_path
        try:
            document = load_normalized_evidence(evidence_file)
            _validate_target_metadata(target, document)
            raw_items = adapt_target_evidence(document)
        except EvidenceAdapterError as error:
            failure = AdapterFailureRecord(
                target_id=target.target_id,
                evidence_path=target.evidence_path.as_posix(),
                reason=str(error),
            )
            failures.append(failure)
            if strict_adapter_mode:
                raise BenchmarkRunnerError(str(error)) from error
            continue
        target_records = [
            _candidate_record(
                target_id=target.target_id,
                target_class=target.target_class,
                evidence=item,
                comparison=compare_policies(
                    item,
                    manifest.baseline_thresholds,
                    manifest.recall_thresholds,
                    manifest.mmef_thresholds,
                ),
            )
            for item in raw_items
        ]
        target_records = _ordered_records(target_records)
        records.extend(target_records)
        target_summaries.append(
            _target_summary(
                target_id=target.target_id,
                target_name=target.target_name,
                target_class=target.target_class,
                records=target_records,
                failed_adapter_count=0,
            )
        )
    target_summaries = sorted(target_summaries, key=lambda item: item.target_id)
    summary = _benchmark_summary(
        benchmark_id=resolved_benchmark_id,
        target_summaries=target_summaries,
        records=records,
        failures=failures,
    )
    output_files = _write_outputs(
        output_directory=output_directory,
        manifest=manifest.model_copy(update={"benchmark_id": resolved_benchmark_id}),
        records=records,
        target_summaries=target_summaries,
        summary=summary,
        failures=failures,
        audit=BenchmarkRunAudit(
            benchmark_id=resolved_benchmark_id,
            dry_run=False,
            strict_adapter_mode=strict_adapter_mode,
            target_count_planned=len(targets),
            target_count_completed=len(target_summaries),
            candidate_count=len(records),
        ),
    )
    audit = BenchmarkRunAudit(
        benchmark_id=resolved_benchmark_id,
        dry_run=False,
        strict_adapter_mode=strict_adapter_mode,
        target_count_planned=len(targets),
        target_count_completed=len(target_summaries),
        candidate_count=len(records),
        output_files=output_files,
    )
    _atomic_json(output_directory / "run_audit.json", audit.model_dump(mode="json"))
    return BenchmarkRunResult(
        benchmark_id=resolved_benchmark_id,
        output_directory=output_directory,
        dry_run=False,
        technical_success=True,
        scientific_interpretation_ready=summary.scientific_interpretation_ready,
        candidate_records=records,
        target_summaries=target_summaries,
        benchmark_summary=summary,
        adapter_failures=failures,
        planned_targets=targets,
    )


def _filtered_targets(
    manifest: BenchmarkRunManifest,
    target_id: str | None,
    target_class: str | None,
    benchmark_split: str | None,
) -> list[BenchmarkTargetDefinition]:
    targets = manifest.targets
    if target_id is not None:
        targets = [target for target in targets if target.target_id == target_id]
    if target_class is not None:
        targets = [target for target in targets if target.target_class == target_class]
    if benchmark_split is not None:
        targets = [target for target in targets if target.benchmark_split == benchmark_split]
    return sorted(targets, key=lambda item: item.target_id)


def _validate_evidence_paths(base: Path, targets: list[BenchmarkTargetDefinition]) -> None:
    for target in targets:
        evidence_file = base / target.evidence_path
        if not evidence_file.exists():
            raise BenchmarkRunnerError(f"evidence file is missing: {target.evidence_path}")


def _validate_target_metadata(
    target: BenchmarkTargetDefinition,
    document: NormalizedEvidenceDocument,
) -> None:
    mismatches = []
    if document.target.target_id != target.target_id:
        mismatches.append("target_id")
    if document.target.target_name != target.target_name:
        mismatches.append("target_name")
    if document.target.target_class != target.target_class:
        mismatches.append("target_class")
    if mismatches:
        raise EvidenceAdaptationError(
            "evidence target metadata does not match manifest target: "
            + ", ".join(sorted(mismatches))
        )


def _candidate_record(
    *,
    target_id: str,
    target_class: str,
    evidence: RawMatchEvidence,
    comparison: PolicyComparison,
) -> CandidatePolicyComparisonRecord:
    labels = ["benchmark_policy_ordering"]
    warnings = []
    if evidence.chain_ambiguity:
        warnings.append("chain_ambiguity_present")
    return CandidatePolicyComparisonRecord(
        target_id=target_id,
        target_class=target_class,
        candidate_id=evidence.candidate_id,
        literature_pocket_id=evidence.literature_pocket_id,
        raw_evidence=evidence.model_dump(mode="json"),
        baseline_decision=comparison.baseline_decision,
        recall_decision=comparison.recall_decision,
        mmef_decision=comparison.mmef_decision,
        policies_agree=comparison.policies_agree,
        disagreement_summary=comparison.disagreement_summary,
        benchmark_labels=labels,
        warnings=warnings,
    )


def _ordered_records(
    records: list[CandidatePolicyComparisonRecord],
) -> list[CandidatePolicyComparisonRecord]:
    return sorted(
        records,
        key=lambda item: (
            not item.mmef_decision.eligible_for_ranking,
            not item.mmef_decision.strictly_accepted,
            -(item.raw_evidence.get("unique_recall") or 0.0),
            -(item.raw_evidence.get("precision") or 0.0),
            -(item.raw_evidence.get("jaccard") or 0.0),
            item.candidate_id,
        ),
    )


def _target_summary(
    *,
    target_id: str,
    target_name: str,
    target_class: str,
    records: list[CandidatePolicyComparisonRecord],
    failed_adapter_count: int,
) -> TargetPolicySummary:
    return TargetPolicySummary(
        target_id=target_id,
        target_name=target_name,
        target_class=target_class,
        total_candidates=len(records),
        contact_bearing_candidate_count=sum(
            1 for item in records if item.raw_evidence["valid_contact_count"] > 0
        ),
        baseline_eligible_count=_eligible_count(records, PolicyName.BASELINE_HARD_THRESHOLD),
        recall_eligible_count=_eligible_count(records, PolicyName.RECALL_DRIVEN),
        mmef_eligible_count=_eligible_count(records, PolicyName.MMEF),
        baseline_strict_count=_strict_count(records, PolicyName.BASELINE_HARD_THRESHOLD),
        recall_strict_count=_strict_count(records, PolicyName.RECALL_DRIVEN),
        mmef_strict_count=_strict_count(records, PolicyName.MMEF),
        best_candidate_by_policy={
            policy.value: _best_candidate(records, policy) for policy in PolicyName
        },
        best_recall_by_policy={
            policy.value: _best_metric(records, policy, "unique_recall")
            for policy in PolicyName
        },
        best_precision_by_policy={
            policy.value: _best_metric(records, policy, "precision")
            for policy in PolicyName
        },
        best_jaccard_by_policy={
            policy.value: _best_metric(records, policy, "jaccard")
            for policy in PolicyName
        },
        policy_agreement_count=sum(1 for item in records if item.policies_agree),
        policy_disagreement_count=sum(1 for item in records if not item.policies_agree),
        indeterminate_count=sum(
            1
            for item in records
            for decision in (
                item.baseline_decision,
                item.recall_decision,
                item.mmef_decision,
            )
            if decision.candidate_state.value == "indeterminate"
        ),
        failed_adapter_count=failed_adapter_count,
    )


def _benchmark_summary(
    *,
    benchmark_id: str,
    target_summaries: list[TargetPolicySummary],
    records: list[CandidatePolicyComparisonRecord],
    failures: list[AdapterFailureRecord],
) -> BenchmarkPolicySummary:
    candidate_count = len(records)
    disagreement_count = sum(1 for item in records if not item.policies_agree)
    indeterminate_count = sum(summary.indeterminate_count for summary in target_summaries)
    status = BenchmarkStatus.TECHNICAL_SUCCESS if not failures else BenchmarkStatus.PARTIAL
    return BenchmarkPolicySummary(
        benchmark_id=benchmark_id,
        target_count=len(target_summaries),
        candidate_count=candidate_count,
        baseline_eligible_count=sum(item.baseline_eligible_count for item in target_summaries),
        recall_eligible_count=sum(item.recall_eligible_count for item in target_summaries),
        mmef_eligible_count=sum(item.mmef_eligible_count for item in target_summaries),
        baseline_strict_count=sum(item.baseline_strict_count for item in target_summaries),
        recall_strict_count=sum(item.recall_strict_count for item in target_summaries),
        mmef_strict_count=sum(item.mmef_strict_count for item in target_summaries),
        policy_agreement_rate=0.0
        if candidate_count == 0
        else (candidate_count - disagreement_count) / candidate_count,
        policy_disagreement_rate=(
            0.0 if candidate_count == 0 else disagreement_count / candidate_count
        ),
        indeterminate_rate=0.0 if candidate_count == 0 else indeterminate_count / candidate_count,
        per_target_summaries=target_summaries,
        per_class_summaries=_class_summaries(target_summaries),
        warnings=[],
        benchmark_status=status,
        technical_success=True,
        scientific_interpretation_ready=bool(target_summaries and records),
    )


def _class_summaries(target_summaries: list[TargetPolicySummary]) -> list[ClassPolicySummary]:
    grouped: dict[str, list[TargetPolicySummary]] = defaultdict(list)
    for summary in target_summaries:
        grouped[summary.target_class].append(summary)
    return [
        ClassPolicySummary(
            target_class=target_class,
            target_count=len(items),
            candidate_count=sum(item.total_candidates for item in items),
            baseline_eligible_count=sum(item.baseline_eligible_count for item in items),
            recall_eligible_count=sum(item.recall_eligible_count for item in items),
            mmef_eligible_count=sum(item.mmef_eligible_count for item in items),
            baseline_strict_count=sum(item.baseline_strict_count for item in items),
            recall_strict_count=sum(item.recall_strict_count for item in items),
            mmef_strict_count=sum(item.mmef_strict_count for item in items),
        )
        for target_class, items in sorted(grouped.items())
    ]


def _eligible_count(records: list[CandidatePolicyComparisonRecord], policy: PolicyName) -> int:
    return sum(1 for item in records if _decision_for(item, policy).eligible_for_ranking)


def _strict_count(records: list[CandidatePolicyComparisonRecord], policy: PolicyName) -> int:
    return sum(1 for item in records if _decision_for(item, policy).strictly_accepted)


def _best_candidate(
    records: list[CandidatePolicyComparisonRecord],
    policy: PolicyName,
) -> str | None:
    eligible = [
        item
        for item in _ordered_records_for_policy(records, policy)
        if _decision_for(item, policy).eligible_for_ranking
    ]
    return eligible[0].candidate_id if eligible else None


def _ordered_records_for_policy(
    records: list[CandidatePolicyComparisonRecord],
    policy: PolicyName,
) -> list[CandidatePolicyComparisonRecord]:
    return sorted(
        records,
        key=lambda item: (
            not _decision_for(item, policy).eligible_for_ranking,
            not _decision_for(item, policy).strictly_accepted,
            -(item.raw_evidence.get("unique_recall") or 0.0),
            -(item.raw_evidence.get("precision") or 0.0),
            -(item.raw_evidence.get("jaccard") or 0.0),
            item.candidate_id,
        ),
    )


def _best_metric(
    records: list[CandidatePolicyComparisonRecord],
    policy: PolicyName,
    metric: str,
) -> float | None:
    best = _best_candidate(records, policy)
    if best is None:
        return None
    record = next(item for item in records if item.candidate_id == best)
    value = record.raw_evidence.get(metric)
    return float(value) if value is not None else None


def _decision_for(record: CandidatePolicyComparisonRecord, policy: PolicyName) -> PolicyDecision:
    if policy == PolicyName.BASELINE_HARD_THRESHOLD:
        return record.baseline_decision
    if policy == PolicyName.RECALL_DRIVEN:
        return record.recall_decision
    return record.mmef_decision


def _write_outputs(
    *,
    output_directory: Path,
    manifest: BenchmarkRunManifest,
    records: list[CandidatePolicyComparisonRecord],
    target_summaries: list[TargetPolicySummary],
    summary: BenchmarkPolicySummary,
    failures: list[AdapterFailureRecord],
    audit: BenchmarkRunAudit,
) -> list[str]:
    files = [
        "benchmark_manifest.json",
        "candidate_policy_decisions.json",
        "candidate_policy_decisions.csv",
        "policy_comparisons.json",
        "target_policy_summaries.json",
        "target_policy_summaries.csv",
        "benchmark_policy_summary.json",
        "benchmark_policy_summary.md",
        "policy_disagreements.csv",
        "adapter_failures.json",
        "run_audit.json",
    ]
    _atomic_json(output_directory / "benchmark_manifest.json", manifest.model_dump(mode="json"))
    _atomic_json(
        output_directory / "candidate_policy_decisions.json",
        [item.model_dump(mode="json") for item in records],
    )
    _atomic_csv(
        output_directory / "candidate_policy_decisions.csv",
        _candidate_rows(records),
        CANDIDATE_CSV_FIELDS,
    )
    _atomic_json(
        output_directory / "policy_comparisons.json",
        [_comparison_payload(item) for item in records],
    )
    _atomic_json(
        output_directory / "target_policy_summaries.json",
        [item.model_dump(mode="json") for item in target_summaries],
    )
    _atomic_csv(
        output_directory / "target_policy_summaries.csv",
        _target_rows(target_summaries),
        TARGET_CSV_FIELDS,
    )
    _atomic_json(
        output_directory / "benchmark_policy_summary.json",
        summary.model_dump(mode="json"),
    )
    _atomic_text(
        output_directory / "benchmark_policy_summary.md",
        benchmark_summary_markdown(summary, failures),
    )
    _atomic_csv(
        output_directory / "policy_disagreements.csv",
        [row for row in _candidate_rows(records) if row["policies_agree"] == "False"],
        CANDIDATE_CSV_FIELDS,
    )
    _atomic_json(
        output_directory / "adapter_failures.json",
        [item.model_dump(mode="json") for item in failures],
    )
    _atomic_json(output_directory / "run_audit.json", audit.model_dump(mode="json"))
    return files


def _candidate_rows(records: list[CandidatePolicyComparisonRecord]) -> list[dict[str, str]]:
    rows = []
    for item in records:
        evidence = item.raw_evidence
        rows.append(
            {
                "target_id": item.target_id,
                "target_class": item.target_class,
                "candidate_id": item.candidate_id,
                "literature_pocket_id": item.literature_pocket_id,
                "valid_contact_count": str(evidence["valid_contact_count"]),
                "unique_recall": str(evidence.get("unique_recall")),
                "precision": str(evidence.get("precision")),
                "jaccard": str(evidence.get("jaccard")),
                "mapping_provenance_complete": str(evidence["mapping_provenance_complete"]),
                "evidence_provenance_complete": str(evidence["evidence_provenance_complete"]),
                "fatal_ambiguity": str(evidence["unresolved_fatal_ambiguity"]),
                "baseline_state": item.baseline_decision.candidate_state.value,
                "baseline_eligible": str(item.baseline_decision.eligible_for_ranking),
                "baseline_strict": str(item.baseline_decision.strictly_accepted),
                "recall_state": item.recall_decision.candidate_state.value,
                "recall_eligible": str(item.recall_decision.eligible_for_ranking),
                "recall_strict": str(item.recall_decision.strictly_accepted),
                "mmef_state": item.mmef_decision.candidate_state.value,
                "mmef_eligible": str(item.mmef_decision.eligible_for_ranking),
                "mmef_strict": str(item.mmef_decision.strictly_accepted),
                "policies_agree": str(item.policies_agree),
                "disagreement_summary": " | ".join(item.disagreement_summary),
            }
        )
    return rows


def _target_rows(summaries: list[TargetPolicySummary]) -> list[dict[str, str]]:
    return [
        {
            "target_id": item.target_id,
            "target_name": item.target_name,
            "target_class": item.target_class,
            "total_candidates": str(item.total_candidates),
            "contact_bearing_candidate_count": str(item.contact_bearing_candidate_count),
            "baseline_eligible_count": str(item.baseline_eligible_count),
            "recall_eligible_count": str(item.recall_eligible_count),
            "mmef_eligible_count": str(item.mmef_eligible_count),
            "baseline_strict_count": str(item.baseline_strict_count),
            "recall_strict_count": str(item.recall_strict_count),
            "mmef_strict_count": str(item.mmef_strict_count),
            "policy_agreement_count": str(item.policy_agreement_count),
            "policy_disagreement_count": str(item.policy_disagreement_count),
            "indeterminate_count": str(item.indeterminate_count),
            "failed_adapter_count": str(item.failed_adapter_count),
        }
        for item in summaries
    ]


def _comparison_payload(record: CandidatePolicyComparisonRecord) -> dict[str, Any]:
    return {
        "target_id": record.target_id,
        "candidate_id": record.candidate_id,
        "baseline_decision": record.baseline_decision.model_dump(mode="json"),
        "recall_decision": record.recall_decision.model_dump(mode="json"),
        "mmef_decision": record.mmef_decision.model_dump(mode="json"),
        "policies_agree": record.policies_agree,
        "disagreement_summary": record.disagreement_summary,
    }


def _atomic_json(path: Path, payload: Any) -> None:
    _atomic_text(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _atomic_csv(path: Path, rows: list[dict[str, str]], fieldnames: list[str]) -> None:
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        newline="",
        dir=path.parent,
        delete=False,
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
        temp_name = handle.name
    os.replace(temp_name, path)


def _atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        newline="",
        dir=path.parent,
        delete=False,
    ) as handle:
        handle.write(content)
        temp_name = handle.name
    os.replace(temp_name, path)
