"""Publication-only provenance reconciliation for case-study packages."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig
from pocket_platform.validation.case_study_report import run_case_study_report_generation


class CaseStudyProvenanceError(RuntimeError):
    """Raised when publication provenance cannot be reconciled safely."""


class CaseStudyProvenanceResult(BaseModel):
    """Result of reconciling one publication case-study package."""

    target_id: str
    case_study_root: Path
    audit_path: Path
    runtime_summary_path: Path
    case_study_summary_path: Path
    case_study_report_path: Path
    inconsistencies_found: list[str] = Field(default_factory=list)
    reconciled_stage_count: int = Field(ge=0)
    scientific_outputs_unchanged: bool


SCIENTIFIC_ARTIFACTS = [
    "matching/evidence_geometry_summary.json",
    "matching/evidence_geometry_metrics.json",
    "ranking/ranking_summary.json",
    "ranking/ranking_table.json",
    "grid/grid_summary.json",
    "grid/grid_points.json",
    "grid/docking_box.json",
    "validation/validation_summary.json",
]

STAGE_ARTIFACTS = {
    "literature_ingestion": ["literature/literature_processing_summary.json"],
    "evidence_extraction": ["evidence/evidence_extraction_summary.json"],
    "evidence_consolidation": ["evidence/evidence_consolidation_summary.json"],
    "residue_mapping": ["mapping/mapping_summary.json", "mapping/residue_mapping.json"],
    "fpocket_export": ["fpocket/fpocket_summary.json", "fpocket/fpocket_candidates.json"],
    "evidence_geometry_matching": [
        "matching/evidence_geometry_summary.json",
        "matching/evidence_geometry_metrics.json",
    ],
    "explainable_ranking": ["ranking/ranking_summary.json", "ranking/ranking_table.json"],
    "grid_generation": ["grid/grid_summary.json", "grid/grid_points.json", "grid/docking_box.json"],
    "retrospective_validation": ["validation/validation_summary.json"],
    "figure_export": ["figures/figure_asset_summary.json"],
    "case_study_report": ["case_study_summary.json", "case_study_report.md"],
}


def reconcile_publication_case_study_provenance(
    *,
    config_path: Path,
    generated_at: str | None = None,
) -> CaseStudyProvenanceResult:
    """Reconcile publication metadata without changing scientific outputs."""

    config = _load_config(config_path)
    case_root = config_path.parent
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    before_hashes = _hash_scientific_artifacts(case_root)

    runtime_path = case_root / "runtime_summary.json"
    runtime_summary = _load_json(runtime_path)
    original_runtime = copy.deepcopy(runtime_summary)
    final_statuses = _final_artifact_statuses(case_root)
    inconsistencies = _inconsistencies(runtime_summary, final_statuses, case_root)
    historical_failures = _historical_failures(runtime_summary, final_statuses)
    reconciled_runtime = _reconciled_runtime_summary(
        runtime_summary=runtime_summary,
        target_id=config.case_study_id,
        timestamp=timestamp,
        final_statuses=final_statuses,
        inconsistencies=inconsistencies,
        historical_failures=historical_failures,
    )
    _write_json(runtime_path, reconciled_runtime)

    audit = _audit_payload(
        config=config,
        case_root=case_root,
        timestamp=timestamp,
        original_runtime=original_runtime,
        reconciled_runtime=reconciled_runtime,
        final_statuses=final_statuses,
        inconsistencies=inconsistencies,
        historical_failures=historical_failures,
        before_hashes=before_hashes,
    )
    audit_path = case_root / "provenance_reconciliation.json"
    after_hashes = _hash_scientific_artifacts(case_root)
    if before_hashes != after_hashes:
        raise CaseStudyProvenanceError("scientific outputs changed during reconciliation")
    audit["scientific_outputs_unchanged"] = True
    audit["scientific_files_sha256_after"] = after_hashes
    _write_json(audit_path, audit)

    report_result = run_case_study_report_generation(
        config_path=config_path,
        generated_at=timestamp,
    )
    final_hashes = _hash_scientific_artifacts(case_root)
    if before_hashes != final_hashes:
        raise CaseStudyProvenanceError("scientific outputs changed during report regeneration")

    return CaseStudyProvenanceResult(
        target_id=config.case_study_id,
        case_study_root=case_root,
        audit_path=audit_path,
        runtime_summary_path=runtime_path,
        case_study_summary_path=report_result.summary_path,
        case_study_report_path=report_result.report_path,
        inconsistencies_found=inconsistencies,
        reconciled_stage_count=len(historical_failures),
        scientific_outputs_unchanged=True,
    )


def _reconciled_runtime_summary(
    *,
    runtime_summary: dict[str, Any],
    target_id: str,
    timestamp: str,
    final_statuses: dict[str, dict[str, Any]],
    inconsistencies: list[str],
    historical_failures: list[dict[str, Any]],
) -> dict[str, Any]:
    reconciled = copy.deepcopy(runtime_summary)
    reconciled.setdefault("target_id", target_id)
    stage_records = reconciled.get("stage_runtimes", [])
    if isinstance(stage_records, list):
        for record in stage_records:
            if not isinstance(record, dict):
                continue
            stage_name = record.get("stage_name")
            status = final_statuses.get(str(stage_name), {})
            record["historical_execution_status"] = record.get("status")
            record["final_artifact_status"] = status.get("status", "unavailable")
            if record.get("status") == "failed" and status.get("status") == "complete":
                record["reconciliation_status"] = "historical_failure_superseded_by_final_artifacts"
            else:
                record["reconciliation_status"] = "consistent_with_final_artifacts"
    reconciled["publication_reconciliation"] = {
        "reconciled_at": timestamp,
        "reconciliation_status": "reconciled",
        "historical_execution_status": "retained",
        "publication_workflow_completion_status": _publication_status(final_statuses),
        "final_artifact_status": final_statuses,
        "inconsistencies_found": inconsistencies,
        "historical_failures_retained": historical_failures,
        "runtime_duration_policy": (
            "durations are historical attempt measurements and are not rewritten "
            "as successful recovered-stage runtimes"
        ),
        "scientific_outputs_policy": "scientific outputs were not recalculated or altered",
    }
    return reconciled


def _audit_payload(
    *,
    config: PublicationCaseStudyConfig,
    case_root: Path,
    timestamp: str,
    original_runtime: dict[str, Any],
    reconciled_runtime: dict[str, Any],
    final_statuses: dict[str, dict[str, Any]],
    inconsistencies: list[str],
    historical_failures: list[dict[str, Any]],
    before_hashes: dict[str, str | None],
) -> dict[str, Any]:
    return {
        "target_id": config.case_study_id,
        "reconciled_at": timestamp,
        "reconciliation_scope": "publication_metadata_only",
        "artifacts_inspected": sorted(
            set(
                SCIENTIFIC_ARTIFACTS
                + [item for items in STAGE_ARTIFACTS.values() for item in items]
            )
        ),
        "inconsistencies_found": inconsistencies,
        "fields_reconciled": [
            "runtime_summary.publication_reconciliation",
            "runtime_summary.stage_runtimes.final_artifact_status",
            "runtime_summary.stage_runtimes.historical_execution_status",
            "runtime_summary.stage_runtimes.reconciliation_status",
            "case_study_summary.provenance_reconciliation",
            "case_study_report.Provenance Reconciliation",
        ],
        "historical_failures_retained": historical_failures,
        "final_artifact_statuses": final_statuses,
        "scientific_fields_checked": _scientific_fields(case_root),
        "scientific_files_sha256_before": before_hashes,
        "scientific_files_sha256_after": {},
        "scientific_outputs_unchanged": False,
        "runtime_before_statuses": _runtime_statuses(original_runtime),
        "runtime_after_statuses": _runtime_statuses(reconciled_runtime),
        "no_scientific_rerun_performed": True,
        "no_ligand_leakage_policy_changed": True,
    }


def _final_artifact_statuses(case_root: Path) -> dict[str, dict[str, Any]]:
    return {
        stage: _stage_status(case_root, artifacts)
        for stage, artifacts in STAGE_ARTIFACTS.items()
    }


def _stage_status(case_root: Path, artifacts: list[str]) -> dict[str, Any]:
    missing = [artifact for artifact in artifacts if not (case_root / artifact).exists()]
    if missing:
        return {
            "status": "unavailable",
            "required_artifacts": artifacts,
            "missing_artifacts": missing,
        }
    return {
        "status": "complete",
        "required_artifacts": artifacts,
        "missing_artifacts": [],
    }


def _inconsistencies(
    runtime_summary: dict[str, Any],
    final_statuses: dict[str, dict[str, Any]],
    case_root: Path,
) -> list[str]:
    inconsistencies: list[str] = []
    for record in runtime_summary.get("stage_runtimes", []):
        if not isinstance(record, dict):
            continue
        stage_name = str(record.get("stage_name"))
        if (
            record.get("status") == "failed"
            and final_statuses.get(stage_name, {}).get("status") == "complete"
        ):
            inconsistencies.append(f"historical_failure_with_complete_final_artifacts:{stage_name}")
    validation = _load_json(case_root / "validation" / "validation_summary.json")
    if validation and _runtime_stage_failed(runtime_summary, "retrospective_validation"):
        inconsistencies.append("runtime_retrospective_failure_superseded_by_validation_summary")
    ranking = _load_json(case_root / "ranking" / "ranking_summary.json")
    grid = _load_json(case_root / "grid" / "grid_summary.json")
    if ranking.get("selected_pocket_id") and grid.get("final_grid_point_count") is not None:
        for stage in ("explainable_ranking", "grid_generation"):
            if _runtime_stage_failed(runtime_summary, stage):
                inconsistencies.append(f"runtime_{stage}_failure_superseded_by_final_artifacts")
    return sorted(set(inconsistencies))


def _historical_failures(
    runtime_summary: dict[str, Any],
    final_statuses: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    for record in runtime_summary.get("stage_runtimes", []):
        if not isinstance(record, dict) or record.get("status") != "failed":
            continue
        stage_name = str(record.get("stage_name"))
        failures.append(
            {
                "stage_name": stage_name,
                "historical_status": "failed",
                "historical_warning": record.get("warning"),
                "final_artifact_status": final_statuses.get(stage_name, {}).get(
                    "status",
                    "unavailable",
                ),
                "reconciliation_status": (
                    "superseded_by_final_artifacts"
                    if final_statuses.get(stage_name, {}).get("status") == "complete"
                    else "retained_as_current_unavailable"
                ),
            }
        )
    return failures


def _publication_status(final_statuses: dict[str, dict[str, Any]]) -> str:
    required = [
        "literature_ingestion",
        "evidence_extraction",
        "evidence_consolidation",
        "residue_mapping",
        "fpocket_export",
        "evidence_geometry_matching",
        "explainable_ranking",
        "grid_generation",
        "retrospective_validation",
        "figure_export",
        "case_study_report",
    ]
    return (
        "complete"
        if all(final_statuses.get(stage, {}).get("status") == "complete" for stage in required)
        else "incomplete"
    )


def _scientific_fields(case_root: Path) -> dict[str, Any]:
    matching = _load_json(case_root / "matching" / "evidence_geometry_summary.json")
    ranking = _load_json(case_root / "ranking" / "ranking_summary.json")
    grid = _load_json(case_root / "grid" / "grid_summary.json")
    validation = _load_json(case_root / "validation" / "validation_summary.json")
    return {
        "matching": {
            "maximum_recall": matching.get("maximum_recall"),
            "maximum_precision": matching.get("maximum_precision"),
            "maximum_jaccard": matching.get("maximum_jaccard"),
            "rankable_candidates": matching.get("rankable_candidates"),
            "total_fpocket_candidates": matching.get("total_fpocket_candidates"),
        },
        "ranking": {
            "selected_pocket_id": ranking.get("selected_pocket_id"),
            "selected_ranking_score": ranking.get("selected_ranking_score"),
            "rankable_candidates": ranking.get("rankable_candidates"),
            "accepted_candidates": ranking.get("accepted_candidates"),
        },
        "grid": {
            "selected_pocket_id": grid.get("selected_pocket_id"),
            "final_grid_point_count": grid.get("final_grid_point_count"),
            "grid_center": grid.get("grid_center"),
            "grid_dimensions": grid.get("grid_dimensions"),
        },
        "validation": {
            "selected_pocket": validation.get("selected_pocket"),
            "ligand_best_candidate": validation.get("ligand_best_candidate"),
            "selected_pocket_equals_ligand_best": validation.get(
                "selected_pocket_equals_ligand_best"
            ),
            "selected_pocket_ligand_coverage": validation.get("selected_pocket_ligand_coverage"),
            "grid_ligand_coverage": validation.get("grid_ligand_coverage"),
        },
    }


def _hash_scientific_artifacts(case_root: Path) -> dict[str, str | None]:
    hashes: dict[str, str | None] = {}
    for artifact in SCIENTIFIC_ARTIFACTS:
        path = case_root / artifact
        hashes[artifact] = _sha256(path) if path.exists() else None
    return hashes


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _runtime_statuses(runtime_summary: dict[str, Any]) -> dict[str, str]:
    statuses: dict[str, str] = {}
    for record in runtime_summary.get("stage_runtimes", []):
        if isinstance(record, dict):
            statuses[str(record.get("stage_name"))] = str(record.get("status"))
    return statuses


def _runtime_stage_failed(runtime_summary: dict[str, Any], stage_name: str) -> bool:
    return _runtime_statuses(runtime_summary).get(stage_name) == "failed"


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        raise CaseStudyProvenanceError("could not load case-study config") from error


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise CaseStudyProvenanceError(f"could not parse JSON artifact: {path}") from error
    return payload if isinstance(payload, dict) else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if _looks_absolute(text):
        raise CaseStudyProvenanceError("refusing to write absolute paths")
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


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    return normalized.startswith("/") or re.search(r"(^|[\s\"'])[A-Za-z]:/", normalized) is not None
