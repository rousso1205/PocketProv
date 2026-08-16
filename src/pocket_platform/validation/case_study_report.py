"""Factual publication report generation for isolated case studies."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig


class CaseStudyReportError(RuntimeError):
    """Raised when a factual case-study report cannot be generated."""


class CaseStudyReportSummary(BaseModel):
    """Top-level factual summary for a publication case study."""

    target: dict[str, Any] = Field(default_factory=dict)
    structure: dict[str, Any] = Field(default_factory=dict)
    literature: dict[str, Any] = Field(default_factory=dict)
    mapping: dict[str, Any] = Field(default_factory=dict)
    pocket_detection: dict[str, Any] = Field(default_factory=dict)
    evidence_geometry: dict[str, Any] = Field(default_factory=dict)
    ranking: dict[str, Any] = Field(default_factory=dict)
    grid: dict[str, Any] = Field(default_factory=dict)
    retrospective_validation: dict[str, Any] = Field(default_factory=dict)
    runtime: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class CaseStudyReportRunResult(BaseModel):
    """Complete publication report generation result."""

    case_study_root: Path
    report_path: Path
    summary_path: Path
    summary: CaseStudyReportSummary


def run_case_study_report_generation(
    *,
    config_path: Path,
    generated_at: str | None = None,
) -> CaseStudyReportRunResult:
    """Generate factual Markdown and JSON summaries from existing artifacts."""

    config = _load_config(config_path)
    case_root = config_path.parent
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    artifacts = _load_artifacts(case_root)
    summary = _summary(config, artifacts, timestamp)
    report = _markdown_report(summary)
    report_path = case_root / "case_study_report.md"
    summary_path = case_root / "case_study_summary.json"
    _write_text(report_path, report)
    _write_json(summary_path, summary)
    return CaseStudyReportRunResult(
        case_study_root=case_root,
        report_path=report_path,
        summary_path=summary_path,
        summary=summary,
    )


def _summary(
    config: PublicationCaseStudyConfig,
    artifacts: dict[str, dict[str, Any]],
    generated_at: str,
) -> CaseStudyReportSummary:
    warnings = _warnings(artifacts)
    target = {
        "target_id": config.case_study_id,
        "target_name": config.target_config.target_name,
        "gene_symbol": config.target_config.gene_symbol,
        "requested_pdb": config.requested_pdb,
        "generated_at": generated_at,
    }
    return CaseStudyReportSummary(
        target=target,
        structure={
            "structure_path": config.structure_path,
            "structure_summary": artifacts["structure_summary"] or None,
        },
        literature=artifacts["literature_processing_summary"],
        mapping=artifacts["mapping_summary"],
        pocket_detection=artifacts["fpocket_summary"],
        evidence_geometry=artifacts["evidence_geometry_summary"],
        ranking=artifacts["ranking_summary"],
        grid=artifacts["grid_summary"],
        retrospective_validation=artifacts["validation_summary"],
        runtime=artifacts["runtime_summary"],
        warnings=warnings,
    )


def _markdown_report(summary: CaseStudyReportSummary) -> str:
    sections = [
        ("Target and Structure", summary.target | summary.structure),
        ("Literature Processing", summary.literature),
        ("Residue Evidence", _evidence_section(summary)),
        ("Residue Mapping", summary.mapping),
        ("Pocket Detection", summary.pocket_detection),
        ("Evidence-to-Geometry Integration", summary.evidence_geometry),
        ("Explainable Ranking", summary.ranking),
        ("Docking-Ready Grid", summary.grid),
        ("Retrospective Validation", summary.retrospective_validation),
        ("Runtime", summary.runtime),
    ]
    lines = [
        "# GSK3B/8VME Publication Case Study Report",
        "",
        "This report is factual and generated from existing publication artifacts only.",
        "Missing values are reported as unavailable.",
        "Ranking scores are scores, not probabilities.",
        "Retrospective ligand data is validation-only.",
        "",
    ]
    for title, payload in sections:
        lines.extend([f"## {title}", ""])
        lines.extend(_payload_lines(payload))
        lines.append("")
    lines.extend(["## Warnings and Unavailable Metrics", ""])
    lines.extend(f"- {warning}" for warning in summary.warnings or ["None"])
    lines.append("")
    return "\n".join(lines)


def _evidence_section(summary: CaseStudyReportSummary) -> dict[str, Any]:
    return {
        "target_attributed_evidence_records": summary.literature.get(
            "target_attributed_evidence_records",
            "unavailable",
        ),
        "unique_normalized_residue_positions": summary.mapping.get(
            "total_unique_literature_residues",
            "unavailable",
        ),
    }


def _payload_lines(payload: dict[str, Any]) -> list[str]:
    if not payload:
        return ["- unavailable"]
    lines: list[str] = []
    for key in sorted(payload):
        value = payload[key]
        formatted = "unavailable" if value is None else value
        if isinstance(formatted, (dict, list)):
            formatted = json.dumps(formatted, sort_keys=True)
        lines.append(f"- {key}: {formatted}")
    return lines


def _warnings(artifacts: dict[str, dict[str, Any]]) -> list[str]:
    warnings: list[str] = []
    for name, payload in artifacts.items():
        if not payload:
            warnings.append(f"{name}_unavailable")
        artifact_warnings = payload.get("warnings")
        if isinstance(artifact_warnings, list):
            warnings.extend(f"{name}:{warning}" for warning in artifact_warnings)
    return sorted(set(warnings))


def _load_artifacts(case_root: Path) -> dict[str, dict[str, Any]]:
    return {
        "literature_processing_summary": _load_json(
            case_root / "literature" / "literature_processing_summary.json"
        ),
        "evidence_extraction_summary": _load_json(
            case_root / "evidence" / "evidence_extraction_summary.json"
        ),
        "mapping_summary": _load_json(case_root / "mapping" / "mapping_summary.json"),
        "structure_summary": _load_json(case_root / "mapping" / "structure_summary.json"),
        "fpocket_summary": _load_json(case_root / "fpocket" / "fpocket_summary.json"),
        "evidence_geometry_summary": _load_json(
            case_root / "matching" / "evidence_geometry_summary.json"
        ),
        "ranking_summary": _load_json(case_root / "ranking" / "ranking_summary.json"),
        "grid_summary": _load_json(case_root / "grid" / "grid_summary.json"),
        "validation_summary": _load_json(case_root / "validation" / "validation_summary.json"),
        "runtime_summary": _load_json(case_root / "runtime_summary.json"),
    }


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        raise CaseStudyReportError("could not load case-study config") from error


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise CaseStudyReportError(f"could not parse JSON artifact: {path}") from error
    return payload if isinstance(payload, dict) else {}


def _write_json(path: Path, payload: BaseModel | dict[str, Any]) -> None:
    data = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
    _write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def _write_text(path: Path, text: str) -> None:
    if _looks_absolute(text):
        raise CaseStudyReportError("refusing to write absolute paths")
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
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
