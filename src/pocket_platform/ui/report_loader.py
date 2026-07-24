"""Read-only report loading helpers for the Streamlit MVP."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class ReportLoadError(RuntimeError):
    """Raised when a local UI report artifact cannot be loaded."""


class Stage8TargetSummary(BaseModel):
    """Compact Stage 8 target summary for display."""

    target_id: str
    target_class: str | None = None
    technical_success: bool
    scientific_validation_passed: bool
    fpocket_candidate_count: int
    rankable_geometric_match_count: int
    selected_result_id: str | None = None
    selected_pocket_kind: str | None = None
    final_grid_point_count: int
    best_geometric_recall: float | None = None
    best_geometric_precision: float | None = None
    best_geometric_jaccard: float | None = None


class PolicyTargetSummary(BaseModel):
    """Compact Stage 9h policy summary for display."""

    target_id: str
    target_class: str
    normalized_candidate_count: int
    baseline_eligible_count: int
    recall_eligible_count: int
    mmef_eligible_count: int
    policy_disagreement_rate: float | None = None
    warnings: list[str] = Field(default_factory=list)


class PosthocTargetSummary(BaseModel):
    """Compact Stage 9i post-hoc validation summary for display."""

    target_id: str
    target_class: str
    ligand_atom_count: int
    ligand_box_coverage: float | None
    ligand_grid_coverage: float | None
    alpha_sphere_coverage: float | None
    known_site_residue_recall: float | None


def load_json(path: Path) -> dict[str, Any]:
    """Load a JSON object from disk."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ReportLoadError(f"could not read report file: {path}") from error
    except json.JSONDecodeError as error:
        raise ReportLoadError(f"report file is not valid JSON: {path}") from error
    if not isinstance(payload, dict):
        raise ReportLoadError(f"report file must contain a JSON object: {path}")
    return payload


def load_markdown(path: Path) -> str:
    """Load Markdown report text from disk."""

    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise ReportLoadError(f"could not read markdown report: {path}") from error


def stage8_summary_from_directory(
    target_id: str,
    directory: Path,
    *,
    target_class: str | None = None,
) -> Stage8TargetSummary:
    """Create a compact display summary from a frozen Stage 8 directory."""

    metrics = load_json(directory / "stage8_metrics.json")
    return Stage8TargetSummary(
        target_id=target_id,
        target_class=target_class,
        technical_success=bool(metrics.get("technical_success")),
        scientific_validation_passed=bool(metrics.get("scientific_validation_passed")),
        fpocket_candidate_count=_int(metrics.get("fpocket_candidate_count")),
        rankable_geometric_match_count=_int(metrics.get("rankable_geometric_match_count")),
        selected_result_id=_optional_str(metrics.get("selected_result_id")),
        selected_pocket_kind=_optional_str(metrics.get("selected_pocket_kind")),
        final_grid_point_count=_int(metrics.get("final_grid_point_count")),
        best_geometric_recall=_optional_float(metrics.get("best_geometric_recall")),
        best_geometric_precision=_optional_float(metrics.get("best_geometric_precision")),
        best_geometric_jaccard=_optional_float(metrics.get("best_geometric_jaccard")),
    )


def policy_summaries_from_stage9h(directory: Path) -> list[PolicyTargetSummary]:
    """Load per-target Stage 9h policy summary rows."""

    payload = load_json(directory / "pilot_benchmark_summary.json")
    rows = payload.get("per_target_results")
    if not isinstance(rows, list):
        raise ReportLoadError("Stage 9h summary has no per_target_results list")
    return [
        PolicyTargetSummary(
            target_id=_required_str(row, "target_id"),
            target_class=_required_str(row, "target_class"),
            normalized_candidate_count=_int(row.get("normalized_candidate_count")),
            baseline_eligible_count=_int(row.get("baseline_eligible_count")),
            recall_eligible_count=_int(row.get("recall_eligible_count")),
            mmef_eligible_count=_int(row.get("mmef_eligible_count")),
            policy_disagreement_rate=_optional_float(row.get("policy_disagreement_rate")),
            warnings=_str_list(row.get("warnings")),
        )
        for row in rows
        if isinstance(row, dict)
    ]


def posthoc_summaries_from_stage9i(directory: Path) -> list[PosthocTargetSummary]:
    """Load per-target Stage 9i retrospective validation rows."""

    payload = load_json(directory / "posthoc_validation_summary.json")
    rows = payload.get("targets")
    if not isinstance(rows, list):
        raise ReportLoadError("Stage 9i summary has no targets list")
    return [
        PosthocTargetSummary(
            target_id=_required_str(row, "target_id"),
            target_class=_required_str(row, "target_class"),
            ligand_atom_count=_int(row.get("ligand_atom_count")),
            ligand_box_coverage=_metric_value(row.get("ligand_box_coverage")),
            ligand_grid_coverage=_metric_value(row.get("ligand_grid_coverage")),
            alpha_sphere_coverage=_metric_value(row.get("alpha_sphere_coverage")),
            known_site_residue_recall=_metric_value(row.get("known_site_residue_recall")),
        )
        for row in rows
        if isinstance(row, dict)
    ]


def artifact_links(directory: Path) -> list[dict[str, str]]:
    """List user-relevant report artifacts in a directory tree."""

    if not directory.exists():
        return []
    suffixes = {".json", ".md", ".csv", ".pdb", ".xyz"}
    rows = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix.lower() in suffixes:
            rows.append(
                {
                    "name": path.name,
                    "relative_path": path.relative_to(directory).as_posix(),
                    "suffix": path.suffix.lower(),
                    "artifact_type": _artifact_type(path.suffix.lower()),
                }
            )
    return rows


def artifact_link_groups(directory: Path) -> dict[str, list[dict[str, str]]]:
    """Group user-relevant report artifacts by display artifact type."""

    groups: dict[str, list[dict[str, str]]] = {
        "JSON report": [],
        "Markdown report": [],
        "CSV table": [],
        "PDB structure/grid": [],
        "XYZ grid": [],
    }
    for row in artifact_links(directory):
        groups.setdefault(row["artifact_type"], []).append(row)
    return {key: value for key, value in groups.items() if value}


def _artifact_type(suffix: str) -> str:
    labels = {
        ".json": "JSON report",
        ".md": "Markdown report",
        ".csv": "CSV table",
        ".pdb": "PDB structure/grid",
        ".xyz": "XYZ grid",
    }
    return labels.get(suffix, "report artifact")


def _metric_value(value: Any) -> float | None:
    if not isinstance(value, dict):
        return None
    return _optional_float(value.get("value"))


def _required_str(payload: dict[str, Any], field_name: str) -> str:
    value = payload.get(field_name)
    if not isinstance(value, str) or not value:
        raise ReportLoadError(f"missing string field: {field_name}")
    return value


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _optional_float(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None
