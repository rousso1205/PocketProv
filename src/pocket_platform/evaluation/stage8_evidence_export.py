"""Export frozen Stage 8 match audits to Stage 9c normalized evidence."""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pocket_platform.evaluation.benchmark_models import (
    NORMALIZED_EVIDENCE_SCHEMA_VERSION,
    NormalizedEvidenceDocument,
    NormalizedEvidenceTarget,
)
from pocket_platform.evaluation.models import RawMatchEvidence
from pocket_platform.evaluation.pilot_models import EvidenceExportResult, PilotTargetDefinition


class Stage8EvidenceExportError(RuntimeError):
    """Raised when frozen Stage 8 artifacts cannot become Stage 9c evidence."""


def export_stage8_normalized_evidence(
    *,
    stage8_output_directory: Path,
    target: PilotTargetDefinition,
    output_path: Path,
) -> EvidenceExportResult:
    """Convert frozen Stage 8 report artifacts into normalized benchmark evidence.

    This adapter reads existing Stage 8 JSON only. It does not rerun matching,
    recompute geometry, use ligand coordinates, or infer missing metrics.
    """

    metrics = _read_json(stage8_output_directory / "stage8_metrics.json")
    state = _read_json(stage8_output_directory / "pipeline_state.json")
    if not bool(metrics.get("technical_success")):
        raise Stage8EvidenceExportError("Stage 8 technical_success is false")
    warnings = []
    if not bool(metrics.get("scientific_validation_passed")):
        warnings.append("stage8_scientific_non_pass_with_usable_evidence")
    match_audits = state.get("match_audits")
    if not isinstance(match_audits, list):
        raise Stage8EvidenceExportError("Stage 8 pipeline_state.match_audits is missing")
    candidates = []
    used_placeholder = False
    for audit in match_audits:
        candidate, placeholder_used = _candidate_from_audit(audit, target.target_id)
        candidates.append(candidate)
        used_placeholder = used_placeholder or placeholder_used
    candidates = sorted(candidates, key=lambda item: item["candidate_id"])
    if used_placeholder:
        warnings.append("missing_literature_pocket_id_placeholder_used")
    document = NormalizedEvidenceDocument(
        schema_version=NORMALIZED_EVIDENCE_SCHEMA_VERSION,
        target=NormalizedEvidenceTarget(
            target_id=target.target_id,
            target_name=target.target_name,
            target_class=target.target_class,
        ),
        candidates=candidates,
    )
    _atomic_json(output_path, document.model_dump(mode="json"))
    return EvidenceExportResult(
        target_id=target.target_id,
        status="succeeded",
        normalized_evidence_path=output_path.name,
        normalized_candidate_count=len(candidates),
        fpocket_candidate_count=_optional_int(metrics.get("fpocket_candidate_count")),
        stage8_status=_stage8_status(metrics),
        warnings=warnings,
    )


def _candidate_from_audit(audit: Any, target_id: str) -> tuple[dict[str, Any], bool]:
    if not isinstance(audit, dict):
        raise Stage8EvidenceExportError("match audit must be a JSON object")
    match_result = _required_mapping(audit, "match_result")
    metrics = _required_mapping(match_result, "metrics")
    candidate = _required_mapping(match_result, "fpocket_candidate")
    literature_pocket = _literature_pocket_id(audit, match_result, target_id)
    candidate_residue_count = _metric_int_or_derived(
        metrics,
        "candidate_residue_count",
        len(candidate.get("residues") or []),
    )
    valid_contact_count = _metric_int_or_derived(
        metrics,
        "valid_contact_count",
        len(match_result.get("contacts") or []),
    )
    raw = {
        "candidate_id": _required_str(candidate, "candidate_id"),
        "literature_pocket_id": literature_pocket["literature_pocket_id"],
        "real_literature_pocket_id": literature_pocket["real_literature_pocket_id"],
        "placeholder_literature_pocket_id": literature_pocket[
            "placeholder_literature_pocket_id"
        ],
        "matched_unique_residue_count": _required_int(
            metrics, "matched_literature_residue_count"
        ),
        "total_unique_literature_residue_count": _required_int(
            metrics, "literature_residue_denominator"
        ),
        "candidate_residue_count": candidate_residue_count,
        "valid_contact_count": valid_contact_count,
        "unique_recall": _required_optional_float(metrics, "literature_recall"),
        "precision": _required_optional_float(metrics, "candidate_precision"),
        "jaccard": _required_optional_float(metrics, "jaccard_similarity"),
        "minimum_contact_distance": _required_optional_float(
            _metric_with_audit_fallback(
                metrics,
                audit,
                "minimum_residue_to_pocket_distance",
                "minimum_residue_to_pocket_distance_angstrom",
            ),
            "minimum_residue_to_pocket_distance",
        ),
        "median_contact_distance": _required_optional_float(
            _metric_with_audit_fallback(
                metrics,
                audit,
                "median_residue_to_pocket_distance",
                "median_residue_to_pocket_distance_angstrom",
            ),
            "median_residue_to_pocket_distance",
        ),
        "maximum_contact_distance": _required_optional_float(
            _metric_with_audit_fallback(
                metrics,
                audit,
                "maximum_residue_to_pocket_distance",
                "maximum_residue_to_pocket_distance_angstrom",
            ),
            "maximum_residue_to_pocket_distance",
        ),
        "mapping_provenance_complete": _bool_with_audit_fallback(
            metrics,
            "mapping_provenance_complete",
            audit.get("mapping_quality") is not None,
        ),
        "evidence_provenance_complete": _bool_with_audit_fallback(
            metrics,
            "evidence_provenance_complete",
            audit.get("evidence_completeness") is not None,
        ),
        "unresolved_fatal_ambiguity": _bool_with_audit_fallback(
            metrics,
            "unresolved_fatal_ambiguity",
            False,
        ),
        "chain_ambiguity": _bool_with_audit_fallback(metrics, "chain_ambiguity", False),
        "existing_match_rejection_reasons": _rejection_reasons(audit),
    }
    try:
        return (
            RawMatchEvidence.model_validate(raw).model_dump(mode="json"),
            literature_pocket["placeholder_literature_pocket_id"] is not None,
        )
    except ValidationError as error:
        raise Stage8EvidenceExportError(
            f"Stage 8 match audit cannot become RawMatchEvidence: {error}"
        ) from error


def _literature_pocket_id(
    audit: dict[str, Any],
    match_result: dict[str, Any],
    target_id: str,
) -> dict[str, str | None]:
    for payload in (
        match_result,
        audit,
        _mapping_or_empty(match_result.get("literature_pocket")),
        _mapping_or_empty(audit.get("literature_pocket")),
    ):
        value = payload.get("literature_pocket_id") or payload.get("pocket_id")
        if isinstance(value, str) and value:
            return {
                "literature_pocket_id": value,
                "real_literature_pocket_id": value,
                "placeholder_literature_pocket_id": None,
            }
    placeholder = f"unknown_literature_pocket:{target_id}"
    return {
        "literature_pocket_id": placeholder,
        "real_literature_pocket_id": None,
        "placeholder_literature_pocket_id": placeholder,
    }


def _mapping_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rejection_reasons(audit: dict[str, Any]) -> list[str]:
    reasons = []
    value = audit.get("rejection_reason")
    if isinstance(value, str) and value:
        reasons.append(value)
    existing = audit.get("existing_match_rejection_reasons")
    if isinstance(existing, list):
        reasons.extend(item for item in existing if isinstance(item, str) and item)
    return sorted(set(reasons))


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise Stage8EvidenceExportError(f"could not read Stage 8 artifact: {path.name}") from error
    except json.JSONDecodeError as error:
        msg = f"Stage 8 artifact is not valid JSON: {path.name}"
        raise Stage8EvidenceExportError(msg) from error
    if not isinstance(payload, dict):
        raise Stage8EvidenceExportError(f"Stage 8 artifact must be a JSON object: {path.name}")
    return payload


def _required_mapping(payload: dict[str, Any], field_name: str) -> dict[str, Any]:
    value = payload.get(field_name)
    if not isinstance(value, dict):
        raise Stage8EvidenceExportError(f"missing object field: {field_name}")
    return value


def _required_str(payload: dict[str, Any], field_name: str) -> str:
    value = payload.get(field_name)
    if not isinstance(value, str) or not value:
        raise Stage8EvidenceExportError(f"missing string field: {field_name}")
    return value


def _required_int(payload: dict[str, Any], field_name: str) -> int:
    value = payload.get(field_name)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise Stage8EvidenceExportError(f"missing non-negative integer field: {field_name}")
    return value


def _metric_int_or_derived(
    metrics: dict[str, Any],
    field_name: str,
    derived_value: int,
) -> int:
    if field_name in metrics:
        return _required_int(metrics, field_name)
    if derived_value < 0:
        raise Stage8EvidenceExportError(f"missing non-negative integer field: {field_name}")
    return derived_value


def _required_bool(payload: dict[str, Any], field_name: str) -> bool:
    value = payload.get(field_name)
    if not isinstance(value, bool):
        raise Stage8EvidenceExportError(f"missing boolean field: {field_name}")
    return value


def _bool_with_audit_fallback(
    metrics: dict[str, Any],
    field_name: str,
    fallback: bool,
) -> bool:
    if field_name in metrics:
        return _required_bool(metrics, field_name)
    return fallback


def _metric_with_audit_fallback(
    metrics: dict[str, Any],
    audit: dict[str, Any],
    metrics_field_name: str,
    audit_field_name: str,
) -> dict[str, Any]:
    if metrics_field_name in metrics:
        return metrics
    return {metrics_field_name: audit.get(audit_field_name)}


def _required_optional_float(payload: dict[str, Any], field_name: str) -> float | None:
    if field_name not in payload:
        raise Stage8EvidenceExportError(f"missing metric field: {field_name}")
    value = payload[field_name]
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise Stage8EvidenceExportError(f"metric field is not numeric: {field_name}")
    float_value = float(value)
    if not math.isfinite(float_value):
        raise Stage8EvidenceExportError(f"metric field is not finite: {field_name}")
    return float_value


def _optional_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _stage8_status(metrics: dict[str, Any]) -> str:
    if bool(metrics.get("stage_passed")):
        return "passed"
    return "technical_success_scientific_non_pass"


def _atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(payload, indent=2, sort_keys=True) + "\n"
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
