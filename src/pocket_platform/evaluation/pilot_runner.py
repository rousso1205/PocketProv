"""Stage 9d pilot multi-protein benchmark runner."""

from __future__ import annotations

import csv
import json
import os
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pocket_platform.evaluation.benchmark_models import BenchmarkRunManifest
from pocket_platform.evaluation.benchmark_runner import BenchmarkRunnerError, run_policy_benchmark
from pocket_platform.evaluation.models import PolicyThresholds
from pocket_platform.evaluation.pilot_models import (
    PilotBenchmarkManifest,
    PilotBenchmarkSummary,
    PilotClassSummary,
    PilotFailureCategory,
    PilotRunAudit,
    PilotRunResult,
    PilotTargetDefinition,
    PilotTargetResult,
)
from pocket_platform.evaluation.pilot_reporting import pilot_summary_markdown
from pocket_platform.evaluation.stage8_evidence_export import (
    Stage8EvidenceExportError,
    export_stage8_normalized_evidence,
)

TARGET_RESULT_FIELDS = [
    "target_id",
    "target_class",
    "technical_success",
    "stage8_status",
    "evidence_export_status",
    "stage9c_status",
    "retrospective_validation_status",
    "fpocket_candidate_count",
    "normalized_candidate_count",
    "baseline_eligible_count",
    "recall_eligible_count",
    "mmef_eligible_count",
    "baseline_strict_count",
    "recall_strict_count",
    "mmef_strict_count",
    "policy_agreement_rate",
    "policy_disagreement_rate",
    "errors",
    "warnings",
]


class PilotBenchmarkError(RuntimeError):
    """Raised when Stage 9d cannot complete technically."""


class PilotOutputExistsError(PilotBenchmarkError):
    """Raised when the pilot output directory already exists."""


def load_pilot_manifest(path: Path) -> PilotBenchmarkManifest:
    """Load a Stage 9d pilot manifest from JSON."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise PilotBenchmarkError(f"could not read pilot manifest: {error}") from error
    except json.JSONDecodeError as error:
        raise PilotBenchmarkError(f"pilot manifest is not valid JSON: {error}") from error
    try:
        return PilotBenchmarkManifest.model_validate(payload)
    except ValidationError as error:
        raise PilotBenchmarkError(f"pilot manifest validation failed: {error}") from error


def run_pilot_benchmark(
    *,
    manifest_path: Path,
    output_root: Path,
    benchmark_id: str | None = None,
    target_id: str | None = None,
    target_class: str | None = None,
    frozen_output_only: bool = True,
    execute_stage8: bool = False,
    run_retrospective_validation: bool = False,
    strict_target_mode: bool | None = None,
    continue_on_target_failure: bool | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
) -> PilotRunResult:
    """Run a benchmark-only Stage 9d pilot over frozen Stage 8 outputs."""

    manifest = load_pilot_manifest(manifest_path)
    resolved_benchmark_id = benchmark_id or manifest.benchmark_id
    strict_mode = manifest.strict_target_mode if strict_target_mode is None else strict_target_mode
    continue_mode = (
        manifest.continue_on_target_failure
        if continue_on_target_failure is None
        else continue_on_target_failure
    )
    targets = _filtered_targets(manifest, target_id, target_class)
    base = manifest_path.parent
    output_directory = output_root / resolved_benchmark_id

    if execute_stage8 and frozen_output_only:
        raise PilotBenchmarkError("choose either frozen-output mode or execution mode, not both")
    if execute_stage8:
        raise PilotBenchmarkError("Stage 8 execution mode is adapter-ready but not implemented")
    if dry_run:
        _validate_planned_inputs(base, targets)
        return PilotRunResult(
            benchmark_id=resolved_benchmark_id,
            output_directory=output_directory,
            dry_run=True,
            technical_success=True,
            scientific_interpretation_ready=bool(targets),
            planned_targets=targets,
        )
    if output_directory.exists():
        if not overwrite:
            raise PilotOutputExistsError(f"output directory already exists: {output_directory}")
        shutil.rmtree(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)

    results: list[PilotTargetResult] = []
    for target in targets:
        try:
            result = _run_target(
                manifest_base=base,
                output_directory=output_directory,
                benchmark_id=resolved_benchmark_id,
                target=target,
                run_retrospective_validation=run_retrospective_validation,
                strict_target_mode=strict_mode,
            )
        except PilotBenchmarkError as error:
            if strict_mode:
                raise
            result = _failed_target_result(
                target,
                PilotFailureCategory.ANOTHER_EXPLICIT_CATEGORY,
                str(error),
            )
        results.append(result)
        if result.errors and strict_mode:
            raise PilotBenchmarkError(f"target failed in strict mode: {target.target_id}")
        if result.errors and not continue_mode:
            break

    summary = _summary(resolved_benchmark_id, results)
    output_files = _write_outputs(
        output_directory=output_directory,
        manifest=manifest.model_copy(update={"benchmark_id": resolved_benchmark_id}),
        target_results=results,
        summary=summary,
        audit=PilotRunAudit(
            benchmark_id=resolved_benchmark_id,
            dry_run=False,
            frozen_output_only=frozen_output_only,
            target_count_planned=len(targets),
            target_count_completed=sum(1 for item in results if item.technical_success),
        ),
    )
    _atomic_json(
        output_directory / "run_audit.json",
        PilotRunAudit(
            benchmark_id=resolved_benchmark_id,
            dry_run=False,
            frozen_output_only=frozen_output_only,
            target_count_planned=len(targets),
            target_count_completed=sum(1 for item in results if item.technical_success),
            output_files=output_files,
        ).model_dump(mode="json"),
    )
    return PilotRunResult(
        benchmark_id=resolved_benchmark_id,
        output_directory=output_directory,
        dry_run=False,
        technical_success=summary.technical_success,
        scientific_interpretation_ready=summary.scientific_interpretation_ready,
        target_results=results,
        summary=summary,
        planned_targets=targets,
    )


def _run_target(
    *,
    manifest_base: Path,
    output_directory: Path,
    benchmark_id: str,
    target: PilotTargetDefinition,
    run_retrospective_validation: bool,
    strict_target_mode: bool,
) -> PilotTargetResult:
    _validate_target_inputs(manifest_base, target)
    target_directory = output_directory / "targets" / target.target_id
    target_directory.mkdir(parents=True, exist_ok=True)
    if target.stage8_output_path is None:
        return _failed_target_result(
            target,
            PilotFailureCategory.MISSING_INPUT,
            "stage8_output_path is required for frozen-output mode",
        )
    try:
        export = export_stage8_normalized_evidence(
            stage8_output_directory=manifest_base / target.stage8_output_path,
            target=target,
            output_path=target_directory / "normalized_evidence.json",
        )
    except Stage8EvidenceExportError as error:
        return _failed_target_result(
            target,
            PilotFailureCategory.EVIDENCE_EXPORT_FAILURE,
            str(error),
        )
    stage9c_manifest = _stage9c_manifest(
        benchmark_id=f"{benchmark_id}-{target.target_id}",
        target=target,
        target_directory=target_directory,
    )
    stage9c_manifest_path = target_directory / "stage9c_manifest.json"
    _atomic_json(stage9c_manifest_path, stage9c_manifest.model_dump(mode="json"))
    try:
        stage9c = run_policy_benchmark(
            manifest_path=stage9c_manifest_path,
            output_root=target_directory,
            benchmark_id="policy_results",
            strict_adapter_mode=strict_target_mode,
            overwrite=True,
        )
    except BenchmarkRunnerError as error:
        return _failed_target_result(
            target,
            PilotFailureCategory.POLICY_BENCHMARK_FAILURE,
            str(error),
        )
    policy_summary = stage9c.benchmark_summary
    if policy_summary is None:
        return _failed_target_result(
            target,
            PilotFailureCategory.POLICY_BENCHMARK_FAILURE,
            "Stage 9c summary is missing",
        )
    retrospective = _retrospective_summary(
        manifest_base=manifest_base,
        target=target,
        stage9c_records=stage9c.candidate_records,
        enabled=run_retrospective_validation,
    )
    result = PilotTargetResult(
        target_id=target.target_id,
        target_class=target.target_class,
        technical_success=True,
        stage8_status=export.stage8_status,
        evidence_export_status=export.status,
        stage9c_status="succeeded",
        retrospective_validation_status=retrospective["status"],
        fpocket_candidate_count=export.fpocket_candidate_count or 0,
        normalized_candidate_count=export.normalized_candidate_count,
        baseline_eligible_count=policy_summary.baseline_eligible_count,
        recall_eligible_count=policy_summary.recall_eligible_count,
        mmef_eligible_count=policy_summary.mmef_eligible_count,
        baseline_strict_count=policy_summary.baseline_strict_count,
        recall_strict_count=policy_summary.recall_strict_count,
        mmef_strict_count=policy_summary.mmef_strict_count,
        policy_agreement_rate=policy_summary.policy_agreement_rate,
        policy_disagreement_rate=policy_summary.policy_disagreement_rate,
        known_pocket_top1_by_policy=retrospective["top1"],
        known_pocket_top3_by_policy=retrospective["top3"],
        ligand_box_coverage=retrospective["ligand_box_coverage"],
        ligand_grid_coverage=retrospective["ligand_grid_coverage"],
        alpha_sphere_coverage=retrospective["alpha_sphere_coverage"],
        warnings=export.warnings + retrospective["warnings"],
    )
    _atomic_json(target_directory / "target_summary.json", result.model_dump(mode="json"))
    _atomic_json(
        target_directory / "retrospective_validation_summary.json",
        retrospective["payload"],
    )
    _atomic_text(target_directory / "target_summary.md", _target_markdown(result))
    return result


def _stage9c_manifest(
    *,
    benchmark_id: str,
    target: PilotTargetDefinition,
    target_directory: Path,
) -> BenchmarkRunManifest:
    _ = target_directory
    thresholds = _default_policy_thresholds()
    return BenchmarkRunManifest(
        benchmark_id=benchmark_id,
        targets=[
            {
                "target_id": target.target_id,
                "target_name": target.target_name,
                "target_class": target.target_class,
                "evidence_path": "normalized_evidence.json",
                "benchmark_split": target.benchmark_split,
                "notes": target.notes,
            }
        ],
        baseline_thresholds=thresholds,
        recall_thresholds=thresholds.model_copy(update={"minimum_precision": 0.0}),
        mmef_thresholds=thresholds,
        output_root=Path("policy_results"),
        metadata={"source": "stage9d_pilot"},
    )


def _default_policy_thresholds() -> PolicyThresholds:
    return PolicyThresholds(
        minimum_unique_recall=0.75,
        minimum_precision=0.2,
        minimum_jaccard=0.5,
        maximum_contact_distance=12.0,
        minimum_valid_contact_count=1,
        require_mapping_provenance=True,
        require_evidence_provenance=True,
        reject_fatal_ambiguity=True,
    )


def _retrospective_summary(
    *,
    manifest_base: Path,
    target: PilotTargetDefinition,
    stage9c_records: list[Any],
    enabled: bool,
) -> dict[str, Any]:
    empty: dict[str, Any] = {
        "status": "not_requested" if not enabled else "unavailable",
        "top1": {},
        "top3": {},
        "ligand_box_coverage": None,
        "ligand_grid_coverage": None,
        "alpha_sphere_coverage": None,
        "warnings": [],
        "payload": {"status": "not_requested" if not enabled else "unavailable"},
    }
    if not enabled:
        return empty
    if target.retrospective_validation_path is None:
        empty["warnings"] = [PilotFailureCategory.RETROSPECTIVE_VALIDATION_UNAVAILABLE.value]
        return empty
    path = manifest_base / target.retrospective_validation_path
    if not path.exists():
        empty["warnings"] = [PilotFailureCategory.RETROSPECTIVE_VALIDATION_UNAVAILABLE.value]
        return empty
    payload = _read_json(path)
    known = {
        item for item in payload.get("known_pocket_candidate_ids", []) if isinstance(item, str)
    }
    top1: dict[str, bool | None] = {}
    top3: dict[str, bool | None] = {}
    for policy_name in ("baseline_hard_threshold", "recall_driven", "mmef"):
        ordered = [
            record.candidate_id
            for record in stage9c_records
            if getattr(record, f"{_policy_attr(policy_name)}_decision").eligible_for_ranking
        ]
        top1[policy_name] = None if not known else bool(ordered[:1] and ordered[0] in known)
        top3[policy_name] = None if not known else bool(known & set(ordered[:3]))
    return {
        "status": "available",
        "top1": top1,
        "top3": top3,
        "ligand_box_coverage": _optional_float(payload.get("ligand_box_coverage")),
        "ligand_grid_coverage": _optional_float(payload.get("ligand_grid_coverage")),
        "alpha_sphere_coverage": _optional_float(payload.get("alpha_sphere_coverage")),
        "warnings": [],
        "payload": payload,
    }


def _policy_attr(policy_name: str) -> str:
    if policy_name == "baseline_hard_threshold":
        return "baseline"
    if policy_name == "recall_driven":
        return "recall"
    return "mmef"


def _summary(benchmark_id: str, results: list[PilotTargetResult]) -> PilotBenchmarkSummary:
    completed = [item for item in results if item.technical_success]
    classes = _class_summaries(results)
    candidate_count = sum(item.normalized_candidate_count for item in results)
    failures = sorted({error.split(":", 1)[0] for item in results for error in item.errors})
    return PilotBenchmarkSummary(
        benchmark_id=benchmark_id,
        target_count=len(results),
        completed_target_count=len(completed),
        failed_target_count=len(results) - len(completed),
        protein_class_count=len({item.target_class for item in results}),
        candidate_count=candidate_count,
        baseline_eligible_count=sum(item.baseline_eligible_count for item in results),
        recall_eligible_count=sum(item.recall_eligible_count for item in results),
        mmef_eligible_count=sum(item.mmef_eligible_count for item in results),
        baseline_strict_count=sum(item.baseline_strict_count for item in results),
        recall_strict_count=sum(item.recall_strict_count for item in results),
        mmef_strict_count=sum(item.mmef_strict_count for item in results),
        policy_agreement_rate=_weighted_rate(results, "policy_agreement_rate"),
        policy_disagreement_rate=_weighted_rate(results, "policy_disagreement_rate"),
        top1_recovery_by_policy=_recovery(results, "known_pocket_top1_by_policy"),
        top3_recovery_by_policy=_recovery(results, "known_pocket_top3_by_policy"),
        ligand_coverage_summaries={
            "ligand_box_coverage": _mean_optional([item.ligand_box_coverage for item in results]),
            "ligand_grid_coverage": _mean_optional([item.ligand_grid_coverage for item in results]),
            "alpha_sphere_coverage": _mean_optional(
                [item.alpha_sphere_coverage for item in results]
            ),
        },
        per_target_results=sorted(results, key=lambda item: item.target_id),
        per_class_summaries=classes,
        failure_categories=failures,
        technical_success=not failures,
        scientific_interpretation_ready=bool(completed and candidate_count),
        warnings=[],
    )


def _class_summaries(results: list[PilotTargetResult]) -> list[PilotClassSummary]:
    grouped: dict[str, list[PilotTargetResult]] = defaultdict(list)
    for result in results:
        grouped[result.target_class].append(result)
    return [
        PilotClassSummary(
            target_class=target_class,
            target_count=len(items),
            candidate_count=sum(item.normalized_candidate_count for item in items),
            baseline_eligible_count=sum(item.baseline_eligible_count for item in items),
            recall_eligible_count=sum(item.recall_eligible_count for item in items),
            mmef_eligible_count=sum(item.mmef_eligible_count for item in items),
            baseline_strict_count=sum(item.baseline_strict_count for item in items),
            recall_strict_count=sum(item.recall_strict_count for item in items),
            mmef_strict_count=sum(item.mmef_strict_count for item in items),
        )
        for target_class, items in sorted(grouped.items())
    ]


def _write_outputs(
    *,
    output_directory: Path,
    manifest: PilotBenchmarkManifest,
    target_results: list[PilotTargetResult],
    summary: PilotBenchmarkSummary,
    audit: PilotRunAudit,
) -> list[str]:
    files = [
        "pilot_manifest.json",
        "target_results.json",
        "target_results.csv",
        "pilot_benchmark_summary.json",
        "pilot_benchmark_summary.md",
        "policy_comparison_summary.json",
        "policy_disagreements.csv",
        "evidence_export_failures.json",
        "target_failures.json",
        "run_audit.json",
    ]
    _atomic_json(output_directory / "pilot_manifest.json", manifest.model_dump(mode="json"))
    _atomic_json(
        output_directory / "target_results.json",
        [item.model_dump(mode="json") for item in target_results],
    )
    _atomic_csv(output_directory / "target_results.csv", _target_rows(target_results))
    _atomic_json(output_directory / "pilot_benchmark_summary.json", summary.model_dump(mode="json"))
    _atomic_text(output_directory / "pilot_benchmark_summary.md", pilot_summary_markdown(summary))
    _atomic_json(output_directory / "policy_comparison_summary.json", _policy_summary(summary))
    _atomic_csv(output_directory / "policy_disagreements.csv", _disagreement_rows(target_results))
    _atomic_json(
        output_directory / "evidence_export_failures.json",
        [
            item.model_dump(mode="json")
            for item in target_results
            if item.evidence_export_status != "succeeded"
        ],
    )
    _atomic_json(
        output_directory / "target_failures.json",
        [item.model_dump(mode="json") for item in target_results if item.errors],
    )
    _atomic_json(output_directory / "run_audit.json", audit.model_dump(mode="json"))
    return files


def _policy_summary(summary: PilotBenchmarkSummary) -> dict[str, Any]:
    return {
        "benchmark_id": summary.benchmark_id,
        "baseline_eligible_count": summary.baseline_eligible_count,
        "recall_eligible_count": summary.recall_eligible_count,
        "mmef_eligible_count": summary.mmef_eligible_count,
        "policy_agreement_rate": summary.policy_agreement_rate,
        "policy_disagreement_rate": summary.policy_disagreement_rate,
        "top1_recovery_by_policy": summary.top1_recovery_by_policy,
        "top3_recovery_by_policy": summary.top3_recovery_by_policy,
        "statement": "benchmark_policy_ordering is not production ranking",
    }


def _target_rows(results: list[PilotTargetResult]) -> list[dict[str, str]]:
    return [
        {
            "target_id": item.target_id,
            "target_class": item.target_class,
            "technical_success": str(item.technical_success),
            "stage8_status": item.stage8_status,
            "evidence_export_status": item.evidence_export_status,
            "stage9c_status": item.stage9c_status,
            "retrospective_validation_status": item.retrospective_validation_status,
            "fpocket_candidate_count": str(item.fpocket_candidate_count),
            "normalized_candidate_count": str(item.normalized_candidate_count),
            "baseline_eligible_count": str(item.baseline_eligible_count),
            "recall_eligible_count": str(item.recall_eligible_count),
            "mmef_eligible_count": str(item.mmef_eligible_count),
            "baseline_strict_count": str(item.baseline_strict_count),
            "recall_strict_count": str(item.recall_strict_count),
            "mmef_strict_count": str(item.mmef_strict_count),
            "policy_agreement_rate": str(item.policy_agreement_rate),
            "policy_disagreement_rate": str(item.policy_disagreement_rate),
            "errors": " | ".join(item.errors),
            "warnings": " | ".join(item.warnings),
        }
        for item in results
    ]


def _disagreement_rows(results: list[PilotTargetResult]) -> list[dict[str, str]]:
    return [
        row
        for row in _target_rows(results)
        if row["policy_disagreement_rate"] not in {"None", "0.0"}
    ]


def _failed_target_result(
    target: PilotTargetDefinition,
    category: PilotFailureCategory,
    message: str,
) -> PilotTargetResult:
    return PilotTargetResult(
        target_id=target.target_id,
        target_class=target.target_class,
        technical_success=False,
        stage8_status="failed",
        evidence_export_status="failed",
        stage9c_status="not_run",
        retrospective_validation_status="not_run",
        errors=[f"{category.value}: {message}"],
    )


def _filtered_targets(
    manifest: PilotBenchmarkManifest,
    target_id: str | None,
    target_class: str | None,
) -> list[PilotTargetDefinition]:
    targets = [target for target in manifest.targets if target.enabled]
    if target_id is not None:
        targets = [target for target in targets if target.target_id == target_id]
    if target_class is not None:
        targets = [target for target in targets if target.target_class == target_class]
    return sorted(targets, key=lambda item: item.target_id)


def _validate_planned_inputs(base: Path, targets: list[PilotTargetDefinition]) -> None:
    for target in targets:
        _validate_target_inputs(base, target)


def _validate_target_inputs(base: Path, target: PilotTargetDefinition) -> None:
    for path in (target.structure_path, target.article_path):
        if not (base / path).exists():
            raise PilotBenchmarkError(f"missing input for {target.target_id}: {path}")
    if target.stage8_output_path is not None and not (base / target.stage8_output_path).exists():
        raise PilotBenchmarkError(f"missing Stage 8 output for {target.target_id}")


def _weighted_rate(results: list[PilotTargetResult], field_name: str) -> float | None:
    values = [
        getattr(item, field_name)
        for item in results
        if getattr(item, field_name) is not None and item.normalized_candidate_count > 0
    ]
    if not values:
        return None
    return sum(float(value) for value in values) / len(values)


def _recovery(results: list[PilotTargetResult], field_name: str) -> dict[str, float | None]:
    policies = ("baseline_hard_threshold", "recall_driven", "mmef")
    output: dict[str, float | None] = {}
    for policy in policies:
        values = [
            getattr(item, field_name).get(policy)
            for item in results
            if getattr(item, field_name).get(policy) is not None
        ]
        output[policy] = None if not values else sum(1 for value in values if value) / len(values)
    return output


def _mean_optional(values: list[float | None]) -> float | None:
    observed = [value for value in values if value is not None]
    return None if not observed else sum(observed) / len(observed)


def _optional_float(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise PilotBenchmarkError(f"could not read JSON: {path.name}") from error
    except json.JSONDecodeError as error:
        raise PilotBenchmarkError(f"invalid JSON: {path.name}") from error
    if not isinstance(payload, dict):
        raise PilotBenchmarkError(f"JSON file must contain an object: {path.name}")
    return payload


def _target_markdown(result: PilotTargetResult) -> str:
    lines = [
        f"# Stage 9d Target Summary: {result.target_id}",
        "",
        f"- Class: {result.target_class}",
        f"- Technical success: {'yes' if result.technical_success else 'no'}",
        f"- Stage 8 status: {result.stage8_status}",
        f"- Stage 9c status: {result.stage9c_status}",
        f"- Normalized candidates: {result.normalized_candidate_count}",
        "",
        "No ligand coordinates were used in production ranking.",
    ]
    return "\n".join(lines) + "\n"


def _atomic_json(path: Path, payload: Any) -> None:
    _atomic_text(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _atomic_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        newline="",
        dir=path.parent,
        delete=False,
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=TARGET_RESULT_FIELDS)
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
