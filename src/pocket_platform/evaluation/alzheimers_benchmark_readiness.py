"""Readiness-only evaluation for the Stage 17 Alzheimer's benchmark."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pocket_platform.config import FileInputSettings
from pocket_platform.evaluation.alzheimers_benchmark_models import (
    ALZHEIMERS8_TARGET_IDS,
    AlzheimerBenchmarkManifest,
    AlzheimerBenchmarkReadinessReport,
    AlzheimerReadinessSummary,
    AlzheimerTargetMetadata,
    AlzheimerTargetReadiness,
    jsonable_model,
    stage17_paths,
)

REQUIRED_STAGE8_FILES_FOR_STAGE9: tuple[str, ...] = (
    "stage8_metrics.json",
    "pipeline_state.json",
)
MINIMUM_STAGE8_METADATA_FIELDS: tuple[str, ...] = (
    "target_id",
    "target_name",
    "gene_symbol",
    "protein_class",
)
PERFORMANCE_FIELD_MARKERS: tuple[str, ...] = (
    "score",
    "recall",
    "precision",
    "jaccard",
    "coverage",
    "eligible_count",
    "stage8_passed",
    "scientific_validation_passed",
)


class AlzheimerBenchmarkReadinessError(RuntimeError):
    """Raised for malformed Stage 17 readiness configuration or execution errors."""


def load_alzheimers_manifest(path: Path) -> AlzheimerBenchmarkManifest:
    """Load the Stage 17 benchmark manifest."""

    payload = _read_json(path, "manifest")
    try:
        return AlzheimerBenchmarkManifest.model_validate(payload)
    except ValidationError as error:
        raise AlzheimerBenchmarkReadinessError(
            f"Alzheimer's benchmark manifest validation failed: {error}"
        ) from error


def load_target_metadata(path: Path) -> AlzheimerTargetMetadata:
    """Load one Stage 17 target metadata file."""

    payload = _read_json(path, "target metadata")
    try:
        return AlzheimerTargetMetadata.model_validate(payload)
    except ValidationError as error:
        raise AlzheimerBenchmarkReadinessError(
            f"target metadata validation failed for {path}: {error}"
        ) from error


def evaluate_alzheimers_benchmark_readiness(
    *,
    benchmark_root: Path,
    generated_at: str | None = None,
    file_settings: FileInputSettings | None = None,
) -> AlzheimerBenchmarkReadinessReport:
    """Evaluate readiness metadata without executing scientific pipeline stages."""

    settings = file_settings or FileInputSettings()
    paths = stage17_paths(benchmark_root)
    manifest = load_alzheimers_manifest(paths.manifest)
    _validate_target_set(manifest)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    readiness = [
        _target_readiness(
            benchmark_root=benchmark_root,
            target_id=target_id,
            settings=settings,
        )
        for target_id in manifest.target_ids
    ]
    readiness = sorted(readiness, key=lambda item: item.target_id)
    return AlzheimerBenchmarkReadinessReport(
        benchmark_name=manifest.benchmark_name,
        milestone=manifest.milestone,
        generated_at=timestamp,
        target_count=len(readiness),
        readiness_summary=_summary(readiness),
        per_target_readiness=readiness,
        missing_structures=[item.target_id for item in readiness if not item.structure_available],
        missing_literature=[item.target_id for item in readiness if not item.literature_available],
        incomplete_metadata=[
            item.target_id for item in readiness if not item.metadata_minimally_complete
        ],
        missing_frozen_stage8_outputs=[
            item.target_id for item in readiness if not item.frozen_stage8_output_available
        ],
        placeholder_only_targets=[item.target_id for item in readiness if item.placeholder_only],
        ready_for_stage8_targets=[item.target_id for item in readiness if item.ready_for_stage8],
        ready_for_stage9_targets=[item.target_id for item in readiness if item.ready_for_stage9],
        ready_for_publication_targets=[
            item.target_id for item in readiness if item.ready_for_publication
        ],
        warnings=_report_warnings(readiness),
    )


def write_alzheimers_readiness_outputs(
    report: AlzheimerBenchmarkReadinessReport,
    benchmark_root: Path,
) -> None:
    """Write Stage 17 readiness reports to canonical paths."""

    paths = stage17_paths(benchmark_root)
    _atomic_json(paths.readiness_json, report.model_dump(mode="json"))
    _atomic_text(paths.readiness_markdown, alzheimers_readiness_markdown(report))


def alzheimers_readiness_markdown(report: AlzheimerBenchmarkReadinessReport) -> str:
    """Render a deterministic Stage 17 readiness report."""

    lines = [
        "# Stage 17 — Alzheimer’s Eight-Target Benchmark Readiness Report",
        "",
        "> This report contains readiness status only. It does not contain benchmark",
        "> performance results, policy comparison results, Stage 8 scientific outputs,",
        "> or post-hoc ligand validation results.",
        "",
        f"- Benchmark name: {report.benchmark_name}",
        f"- Milestone: {report.milestone}",
        f"- Generated at: {report.generated_at}",
        f"- Target count: {report.target_count}",
        f"- Complete targets: {report.readiness_summary.complete_target_count}",
        (
            "- Minimally complete metadata: "
            f"{report.readiness_summary.metadata_minimally_complete_count}"
        ),
        f"- Structures available: {report.readiness_summary.structure_available_count}",
        f"- Literature available: {report.readiness_summary.literature_available_count}",
        (
            "- Frozen Stage 8 outputs available: "
            f"{report.readiness_summary.frozen_stage8_available_count}"
        ),
        f"- Ready for Stage 8: {report.readiness_summary.ready_for_stage8_count}",
        f"- Ready for Stage 9: {report.readiness_summary.ready_for_stage9_count}",
        f"- Ready for publication: {report.readiness_summary.ready_for_publication_count}",
        "",
        "## Per-Target Readiness",
        "",
    ]
    for target in report.per_target_readiness:
        lines.extend(
            [
                f"### {target.target_id}",
                "",
                f"- Metadata complete: {_yes_no(target.metadata_complete)}",
                (
                    "- Metadata minimally complete: "
                    f"{_yes_no(target.metadata_minimally_complete)}"
                ),
                f"- Structure available: {_yes_no(target.structure_available)}",
                f"- Literature available: {_yes_no(target.literature_available)}",
                (
                    "- Frozen Stage 8 output available: "
                    f"{_yes_no(target.frozen_stage8_output_available)}"
                ),
                f"- Placeholder only: {_yes_no(target.placeholder_only)}",
                f"- Ready for Stage 8: {_yes_no(target.ready_for_stage8)}",
                f"- Ready for Stage 9: {_yes_no(target.ready_for_stage9)}",
                f"- Ready for publication: {_yes_no(target.ready_for_publication)}",
                (
                    "- Missing requirements: "
                    f"{', '.join(target.missing_requirements) or 'none'}"
                ),
                (
                    "- Readiness warnings: "
                    f"{', '.join(target.readiness_warnings) or 'none'}"
                ),
                "",
            ]
        )
    lines.extend(
        [
            "## Readiness Scope",
            "",
            "- Stage 17 did not execute Stage 8 or Stage 9.",
            "- Stage 17 did not call GROBID, Ollama, Docker, Fpocket, or network services.",
            "- Stage 17 did not parse PDFs or structures.",
            "- Stage 17 did not generate artificial benchmark results.",
            "- Stage 17 did not modify existing frozen benchmark outputs.",
            "- `ready_for_stage9` requires actual frozen Stage 8 artifacts, not only a directory.",
            "- Publication readiness is conservative and remains false for "
            "placeholder-only targets.",
        ]
    )
    return "\n".join(lines) + "\n"


def _target_readiness(
    *,
    benchmark_root: Path,
    target_id: str,
    settings: FileInputSettings,
) -> AlzheimerTargetReadiness:
    target_root = benchmark_root / "targets" / target_id
    metadata_path = target_root / "metadata" / "target.json"
    missing: list[str] = []
    warnings: list[str] = []
    metadata = load_target_metadata(metadata_path)
    metadata_complete = _metadata_complete(metadata)
    metadata_minimal = _metadata_minimally_complete(metadata)
    if not metadata_complete:
        missing.append("complete_metadata")
    if not metadata_minimal:
        missing.append("minimum_stage8_metadata")
    performance_fields = _performance_fields(jsonable_model(metadata))
    if performance_fields:
        warnings.append(
            "readiness_metadata_contains_forbidden_performance_fields:"
            + ",".join(performance_fields)
        )

    structure_available = _has_available_file(
        target_root / "structure",
        settings.allowed_structure_extensions,
        settings.maximum_structure_size_mb,
    )
    literature_available = _has_available_file(
        target_root / "literature",
        settings.allowed_pdf_extensions,
        settings.maximum_pdf_size_mb,
    )
    if not structure_available:
        missing.append("structure_file")
    if not literature_available:
        missing.append("literature_pdf")

    frozen_stage8 = _frozen_stage8_available(target_root / "stage8")
    if not frozen_stage8:
        missing.append("frozen_stage8_outputs")

    validation_metadata = (target_root / "validation" / "posthoc_validation.json").exists()
    if not validation_metadata:
        missing.append("retrospective_validation_metadata")

    placeholder = _placeholder_only(
        metadata=metadata,
        structure_available=structure_available,
        literature_available=literature_available,
    )
    ready_for_stage8 = (
        metadata_minimal and structure_available and literature_available and not placeholder
    )
    ready_for_stage9 = frozen_stage8 and not placeholder
    ready_for_publication = (
        metadata_complete
        and structure_available
        and literature_available
        and frozen_stage8
        and validation_metadata
        and not placeholder
        and not warnings
    )
    if not ready_for_publication:
        warnings.append("Publication readiness cannot be fully determined from repository.")
    return AlzheimerTargetReadiness(
        target_id=target_id,
        metadata_complete=metadata_complete,
        metadata_minimally_complete=metadata_minimal,
        structure_available=structure_available,
        literature_available=literature_available,
        frozen_stage8_output_available=frozen_stage8,
        placeholder_only=placeholder,
        ready_for_stage8=ready_for_stage8,
        ready_for_stage9=ready_for_stage9,
        ready_for_publication=ready_for_publication,
        missing_requirements=sorted(set(missing)),
        readiness_warnings=sorted(set(warnings)),
    )


def _validate_target_set(manifest: AlzheimerBenchmarkManifest) -> None:
    expected = sorted(ALZHEIMERS8_TARGET_IDS)
    if manifest.target_ids != expected:
        msg = f"manifest target_ids must be exactly {expected}"
        raise AlzheimerBenchmarkReadinessError(msg)
    if manifest.target_count != len(ALZHEIMERS8_TARGET_IDS):
        msg = "manifest target_count must be 8"
        raise AlzheimerBenchmarkReadinessError(msg)


def _metadata_complete(metadata: AlzheimerTargetMetadata) -> bool:
    values = [
        metadata.target_id,
        metadata.target_name,
        metadata.gene_symbol,
        metadata.protein_class,
        metadata.uniprot_id,
        metadata.preferred_pdb,
        metadata.preferred_chain,
        metadata.preferred_ligand,
        metadata.expected_validation_type,
    ]
    return all(_real_value(value) for value in values)


def _metadata_minimally_complete(metadata: AlzheimerTargetMetadata) -> bool:
    return all(
        _real_value(getattr(metadata, field_name))
        for field_name in MINIMUM_STAGE8_METADATA_FIELDS
    )


def _real_value(value: object) -> bool:
    if not isinstance(value, str):
        return False
    stripped = value.strip().lower()
    return bool(stripped) and stripped not in {"placeholder", "pending", "unknown", "todo", "null"}


def _has_available_file(directory: Path, extensions: tuple[str, ...], maximum_mb: int) -> bool:
    if not directory.exists():
        return False
    allowed = {extension.lower() for extension in extensions}
    maximum_bytes = maximum_mb * 1024 * 1024
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.suffix.lower() not in allowed:
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if 0 < size <= maximum_bytes:
            return True
    return False


def _frozen_stage8_available(stage8_directory: Path) -> bool:
    if not stage8_directory.exists():
        return False
    return all((stage8_directory / name).is_file() for name in REQUIRED_STAGE8_FILES_FOR_STAGE9)


def _placeholder_only(
    *,
    metadata: AlzheimerTargetMetadata,
    structure_available: bool,
    literature_available: bool,
) -> bool:
    key_identifiers_missing = not all(
        _real_value(value)
        for value in (
            metadata.target_name,
            metadata.gene_symbol,
            metadata.protein_class,
        )
    )
    status_placeholder = metadata.benchmark_status.value == "placeholder"
    return (
        status_placeholder
        or key_identifiers_missing
        or not structure_available
        or not literature_available
    )


def _summary(readiness: list[AlzheimerTargetReadiness]) -> AlzheimerReadinessSummary:
    return AlzheimerReadinessSummary(
        complete_target_count=sum(1 for item in readiness if item.metadata_complete),
        metadata_minimally_complete_count=sum(
            1 for item in readiness if item.metadata_minimally_complete
        ),
        structure_available_count=sum(1 for item in readiness if item.structure_available),
        literature_available_count=sum(1 for item in readiness if item.literature_available),
        frozen_stage8_available_count=sum(
            1 for item in readiness if item.frozen_stage8_output_available
        ),
        ready_for_stage8_count=sum(1 for item in readiness if item.ready_for_stage8),
        ready_for_stage9_count=sum(1 for item in readiness if item.ready_for_stage9),
        ready_for_publication_count=sum(
            1 for item in readiness if item.ready_for_publication
        ),
    )


def _report_warnings(readiness: list[AlzheimerTargetReadiness]) -> list[str]:
    warnings = {
        warning
        for target in readiness
        for warning in target.readiness_warnings
    }
    warnings.add("readiness_metadata_only_not_benchmark_results")
    warnings.add("existing_pilot_real_benchmark_unchanged")
    return sorted(warnings)


def _performance_fields(payload: dict[str, Any], prefix: str = "") -> list[str]:
    found: list[str] = []
    for key, value in payload.items():
        path = f"{prefix}.{key}" if prefix else key
        lowered = key.lower()
        if any(marker in lowered for marker in PERFORMANCE_FIELD_MARKERS):
            found.append(path)
        if isinstance(value, dict):
            found.extend(_performance_fields(value, path))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                if isinstance(item, dict):
                    found.extend(_performance_fields(item, f"{path}[{index}]"))
    return sorted(found)


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise AlzheimerBenchmarkReadinessError(f"could not read {label}: {path}") from error
    except json.JSONDecodeError as error:
        raise AlzheimerBenchmarkReadinessError(f"{label} is not valid JSON: {path}") from error
    if not isinstance(payload, dict):
        raise AlzheimerBenchmarkReadinessError(f"{label} must contain a JSON object: {path}")
    return payload


def _atomic_json(path: Path, payload: Any) -> None:
    _atomic_text(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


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


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"
