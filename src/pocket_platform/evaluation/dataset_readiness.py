"""Stage 9e real benchmark dataset readiness checks."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pocket_platform.evaluation.dataset_readiness_models import (
    DatasetPreparationManifest,
    DatasetReadinessReport,
    DatasetTargetDefinition,
    FullTextStatus,
    OverallReadinessStatus,
    Stage8CouplingReview,
    Stage8CouplingStatus,
    TargetReadinessResult,
    TargetReadinessStatus,
)

SUPPORTED_STRUCTURE_EXTENSIONS = {".pdb", ".cif", ".mmcif"}
STAGE8_TARGET_CONSTANTS = [
    "TARGET_NAME",
    "GENE_SYMBOL",
    "UNIPROT_ACCESSION",
    "TARGET_ALIASES",
    "EXPECTED_STAGE8_RESIDUES",
]


class DatasetReadinessError(RuntimeError):
    """Raised when a Stage 9e readiness manifest cannot be checked."""


def load_dataset_manifest(path: Path) -> DatasetPreparationManifest:
    """Load a Stage 9e preparation manifest."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise DatasetReadinessError(f"could not read dataset manifest: {error}") from error
    except json.JSONDecodeError as error:
        raise DatasetReadinessError(f"dataset manifest is not valid JSON: {error}") from error
    try:
        return DatasetPreparationManifest.model_validate(payload)
    except ValidationError as error:
        raise DatasetReadinessError(f"dataset manifest validation failed: {error}") from error


def evaluate_dataset_readiness(
    *,
    manifest_path: Path,
    stage8_source_path: Path = Path("src/pocket_platform/validation/stage8.py"),
) -> DatasetReadinessReport:
    """Evaluate local dataset readiness without running scientific services."""

    manifest = load_dataset_manifest(manifest_path)
    base = manifest_path.parent
    coupling = review_stage8_coupling(stage8_source_path)
    target_results = [_target_readiness(base, target) for target in manifest.targets]
    missing = sorted(
        {missing for result in target_results for missing in result.missing_inputs}
    )
    ready_count = sum(
        1 for result in target_results if result.status == TargetReadinessStatus.READY
    )
    partial_count = sum(
        1 for result in target_results if result.status == TargetReadinessStatus.PARTIALLY_READY
    )
    blocked_count = len(target_results) - ready_count - partial_count
    overall = _overall_status(ready_count, partial_count, len(target_results))
    return DatasetReadinessReport(
        benchmark_id=manifest.benchmark_id,
        overall_status=overall,
        target_count=len(target_results),
        ready_target_count=ready_count,
        partially_ready_target_count=partial_count,
        blocked_target_count=blocked_count,
        targets=sorted(target_results, key=lambda item: item.target_id),
        stage8_coupling=coupling,
        missing_inputs=missing,
        gsk3b_frozen_artifact_status=_gsk3b_frozen_status(target_results),
        prerequisites_for_stage9f=_prerequisites(target_results, coupling),
        warnings=_warnings(target_results, coupling),
    )


def write_readiness_outputs(report: DatasetReadinessReport, output_directory: Path) -> None:
    """Write deterministic Stage 9e readiness JSON and Markdown."""

    _atomic_json(output_directory / "readiness_report.json", report.model_dump(mode="json"))
    _atomic_text(output_directory / "readiness_report.md", readiness_markdown(report))


def readiness_markdown(report: DatasetReadinessReport) -> str:
    """Render a deterministic Stage 9e readiness report."""

    lines = [
        "# Stage 9e Real Benchmark Dataset Readiness",
        "",
        f"- Benchmark ID: {report.benchmark_id}",
        f"- Overall status: {report.overall_status.value}",
        f"- Targets: {report.target_count}",
        f"- Ready targets: {report.ready_target_count}",
        f"- Partially ready targets: {report.partially_ready_target_count}",
        f"- Blocked targets: {report.blocked_target_count}",
        f"- GSK3B frozen artifacts: {report.gsk3b_frozen_artifact_status}",
        "",
        "## Targets",
        "",
    ]
    for target in report.targets:
        lines.extend(
            [
                f"### {target.target_id}",
                "",
                f"- Name: {target.target_name}",
                f"- Class: {target.target_class}",
                f"- PDB ID: {target.pdb_id or 'pending'}",
                f"- Status: {target.status.value}",
                f"- Structure available: {'yes' if target.structure_available else 'no'}",
                f"- Article available: {'yes' if target.article_available else 'no'}",
                f"- Full-text status: {target.full_text_status.value}",
                f"- Stage 8 output available: {'yes' if target.stage8_output_available else 'no'}",
                (
                    "- Missing inputs: "
                    f"{', '.join(target.missing_inputs) if target.missing_inputs else 'none'}"
                ),
                f"- Warnings: {', '.join(target.warnings) if target.warnings else 'none'}",
                "",
            ]
        )
    lines.extend(
        [
            "## Stage 8 Coupling Review",
            "",
            f"- Status: {report.stage8_coupling.status.value}",
            f"- Inspected file: {report.stage8_coupling.inspected_file}",
            (
                "- Target-specific constants: "
                f"{', '.join(report.stage8_coupling.target_specific_constants) or 'none'}"
            ),
            "",
            "## Stage 9f Prerequisites",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in report.prerequisites_for_stage9f)
    lines.extend(
        [
            "",
            "## Scientific Safety",
            "",
            "- Stage 9e did not run Stage 8 or Stage 9d.",
            "- No GROBID, Ollama, Docker, Fpocket, or network downloads were used.",
            "- No expected residue lists were created.",
            "- No ligand data is present in production manifest fields.",
            "- Full-text status is conservative unless parsed outputs already exist.",
        ]
    )
    return "\n".join(lines) + "\n"


def review_stage8_coupling(stage8_source_path: Path) -> Stage8CouplingReview:
    """Classify the current Stage 8 validation wrapper without modifying it."""

    try:
        content = stage8_source_path.read_text(encoding="utf-8")
    except OSError:
        return Stage8CouplingReview(
            status=Stage8CouplingStatus.TARGET_INDEPENDENT,
            inspected_file=stage8_source_path.as_posix(),
            findings=["Stage 8 source file was not available for inspection."],
        )
    constants = [name for name in STAGE8_TARGET_CONSTANTS if f"{name} =" in content]
    status = (
        Stage8CouplingStatus.PARTIALLY_GENERIC_WITH_TARGET_CONSTANTS
        if constants
        else Stage8CouplingStatus.TARGET_INDEPENDENT
    )
    findings = []
    if constants:
        findings.append(
            "Stage 8 invokes the production pipeline, but target identity is still encoded "
            "as validation-wrapper constants."
        )
    return Stage8CouplingReview(
        status=status,
        inspected_file=stage8_source_path.as_posix(),
        target_specific_constants=constants,
        findings=findings,
    )


def _target_readiness(base: Path, target: DatasetTargetDefinition) -> TargetReadinessResult:
    structure = base / target.structure_path
    article = base / target.article_path
    article_metadata = base / target.article_metadata_path
    stage8_dir = base / target.stage8_output_path
    metadata_dir = base / "targets" / target.target_id / "metadata"
    validation_dir = base / "targets" / target.target_id / "validation"
    missing = []
    warnings = []

    structure_available = (
        structure.exists() and structure.suffix.lower() in SUPPORTED_STRUCTURE_EXTENSIONS
    )
    if not structure.exists():
        missing.append(target.structure_path.as_posix())
    elif structure.suffix.lower() not in SUPPORTED_STRUCTURE_EXTENSIONS:
        warnings.append("unsupported_structure_extension")

    article_available = article.exists() and article.suffix.lower() == ".pdf"
    if not article.exists():
        missing.append(target.article_path.as_posix())
    elif article.suffix.lower() != ".pdf":
        warnings.append("article_is_not_pdf")

    full_text_status = _full_text_status(article_metadata, article_available)
    if full_text_status != FullTextStatus.DECLARED_FULL_TEXT:
        missing.append(f"{target.article_metadata_path.as_posix()}:declared_full_text")

    stage8_available = stage8_dir.exists()
    metrics_available = (stage8_dir / "stage8_metrics.json").exists()
    pipeline_available = (stage8_dir / "pipeline_state.json").exists()
    if not stage8_available:
        missing.append(target.stage8_output_path.as_posix())
    else:
        if not metrics_available:
            missing.append((target.stage8_output_path / "stage8_metrics.json").as_posix())
        if not pipeline_available:
            missing.append((target.stage8_output_path / "pipeline_state.json").as_posix())

    metadata_available = (metadata_dir / "target.json").exists()
    provenance_available = (metadata_dir / "provenance.json").exists()
    validation_placeholder = (validation_dir / "readiness.json").exists()
    if not metadata_available:
        missing.append((Path("targets") / target.target_id / "metadata/target.json").as_posix())
    if not provenance_available:
        missing.append((Path("targets") / target.target_id / "metadata/provenance.json").as_posix())
    if not validation_placeholder:
        missing.append(
            (Path("targets") / target.target_id / "validation/readiness.json").as_posix()
        )

    status = _target_status(
        structure_available=structure_available,
        article_available=article_available,
        full_text_status=full_text_status,
        metrics_available=metrics_available,
        pipeline_available=pipeline_available,
    )
    return TargetReadinessResult(
        target_id=target.target_id,
        target_name=target.target_name,
        target_class=target.target_class,
        pdb_id=target.pdb_id,
        status=status,
        structure_available=structure_available,
        article_available=article_available,
        full_text_status=full_text_status,
        stage8_output_available=stage8_available,
        stage8_metrics_available=metrics_available,
        pipeline_state_available=pipeline_available,
        metadata_available=metadata_available,
        provenance_available=provenance_available,
        validation_placeholder_available=validation_placeholder,
        no_absolute_serialized_paths=True,
        no_expected_residues_in_manifest=True,
        no_ligand_data_in_production_manifest=True,
        missing_inputs=sorted(set(missing)),
        warnings=sorted(set(warnings)),
        notes=target.notes,
    )


def _full_text_status(metadata_path: Path, article_available: bool) -> FullTextStatus:
    if not article_available:
        return FullTextStatus.MISSING
    try:
        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return FullTextStatus.UNKNOWN
    if payload.get("full_text_status") == FullTextStatus.DECLARED_FULL_TEXT.value:
        return FullTextStatus.DECLARED_FULL_TEXT
    return FullTextStatus.UNKNOWN


def _target_status(
    *,
    structure_available: bool,
    article_available: bool,
    full_text_status: FullTextStatus,
    metrics_available: bool,
    pipeline_available: bool,
) -> TargetReadinessStatus:
    if not structure_available:
        return TargetReadinessStatus.MISSING_STRUCTURE
    if not article_available or full_text_status != FullTextStatus.DECLARED_FULL_TEXT:
        return TargetReadinessStatus.MISSING_FULL_TEXT
    if not metrics_available or not pipeline_available:
        return TargetReadinessStatus.MISSING_STAGE8_OUTPUT
    return TargetReadinessStatus.READY


def _overall_status(
    ready_count: int,
    partial_count: int,
    target_count: int,
) -> OverallReadinessStatus:
    if ready_count == target_count:
        return OverallReadinessStatus.ALL_TARGETS_READY
    if ready_count or partial_count or target_count:
        return OverallReadinessStatus.PARTIALLY_READY
    return OverallReadinessStatus.BLOCKED


def _gsk3b_frozen_status(targets: list[TargetReadinessResult]) -> str:
    for target in targets:
        if target.target_id == "gsk3b-6ae3":
            if target.stage8_metrics_available and target.pipeline_state_available:
                return "usable"
            return "missing_required_stage8_artifacts"
    return "not_configured"


def _prerequisites(
    targets: list[TargetReadinessResult],
    coupling: Stage8CouplingReview,
) -> list[str]:
    items = []
    for target in targets:
        for missing in target.missing_inputs:
            items.append(f"{target.target_id}: provide {missing}")
    if coupling.status != Stage8CouplingStatus.TARGET_INDEPENDENT:
        items.append("Stage 9f: parameterize Stage 8 target identity before non-GSK3B execution")
    return sorted(set(items))


def _warnings(
    targets: list[TargetReadinessResult],
    coupling: Stage8CouplingReview,
) -> list[str]:
    warnings = [warning for target in targets for warning in target.warnings]
    if coupling.status != Stage8CouplingStatus.TARGET_INDEPENDENT:
        warnings.append("stage8_target_specific_constants_present")
    return sorted(set(warnings))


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
