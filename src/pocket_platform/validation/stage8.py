"""Stage 8 validation wrapper around the production analysis pipeline."""

from __future__ import annotations

import json
import math
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, cast

import httpx
from pydantic import BaseModel, Field, field_validator

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import LLMTimeoutError, PocketPlatformError
from pocket_platform.grid.exporter import export_grid_csv, export_grid_pdb, export_grid_xyz
from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
    load_manifest,
    sha256_bytes,
)
from pocket_platform.jobs.manager import JobWorkspace
from pocket_platform.literature.refinement import LiteratureRefinementStage
from pocket_platform.llm.base import LLMClient
from pocket_platform.llm.ollama_client import OllamaClient
from pocket_platform.orchestration.pipeline import (
    AnalysisPipeline,
    AnalysisPipelineRequest,
    InputFilePayload,
    PipelineDependencies,
)
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact
from pocket_platform.schemas.literature import LiteratureRefinementResult
from pocket_platform.validation.grid_selection import (
    RankedPocketSelection,
    docking_box_from_grid_points,
)
from pocket_platform.validation.refinement_policy import (
    RefinementFallbackAudit,
    apply_refinement_exception_fallback,
    apply_refinement_preservation_policy,
)

DEFAULT_STAGE8_TARGET_NAME = "Glycogen synthase kinase-3 beta"
DEFAULT_STAGE8_GENE_SYMBOL = "GSK3B"
DEFAULT_STAGE8_UNIPROT_ACCESSION = "P49841"
DEFAULT_STAGE8_TARGET_ALIASES = ["GSK3B", "P49841", "GSK-3 beta", "GSK-3 beta", "GSK3 beta"]
DEFAULT_STAGE8_EXPECTED_RESIDUES = (
    "Asn64",
    "Lys85",
    "Val110",
    "Asp133",
    "Val135",
    "Leu188",
    "Cys199",
    "Gly262",
)
EXPECTED_STAGE8_RESIDUES = DEFAULT_STAGE8_EXPECTED_RESIDUES
REQUIRED_OUTPUT_NAMES = (
    "preflight.json",
    "pipeline_state.json",
    "job_manifest.json",
    "stage8_metrics.json",
    "stage8_summary.md",
    "complete_report.json",
    "complete_report.md",
)


class PipelineRunner(Protocol):
    """Minimal pipeline interface used by the validation wrapper."""

    def run(self, request: AnalysisPipelineRequest) -> Any:
        """Run a production-compatible analysis request."""


class Stage8TargetConfig(BaseModel):
    """Target identity and post-hoc benchmark metadata for a Stage 8 validation run.

    Expected residues and ligand metadata are retrospective validation inputs only.
    They must not influence production matching, ranking, or grid generation.
    """

    target_id: str | None = None
    target_name: str = Field(min_length=1)
    gene_symbol: str | None = None
    uniprot_id: str | None = None
    target_aliases: list[str] = Field(default_factory=list)
    target_sequence: str | None = None
    target_sequence_id: str | None = None
    expected_residues: tuple[str, ...] = Field(default_factory=tuple)
    retrospective_ligand_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("target_aliases")
    @classmethod
    def _deduplicate_aliases(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        aliases: list[str] = []
        for alias in value:
            cleaned = alias.strip()
            if not cleaned:
                continue
            key = cleaned.casefold()
            if key not in seen:
                seen.add(key)
                aliases.append(cleaned)
        return aliases

    @field_validator("expected_residues")
    @classmethod
    def _deduplicate_expected_residues(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(sorted({item.strip() for item in value if item.strip()}))

    @property
    def safe_target_id(self) -> str:
        """Return a filesystem- and artifact-safe target identifier."""

        raw = self.target_id or self.gene_symbol or self.uniprot_id or self.target_name
        safe = "".join(character.lower() if character.isalnum() else "-" for character in raw)
        compact = "-".join(part for part in safe.split("-") if part)
        return compact or "target"


def gsk3b_stage8_target_config() -> Stage8TargetConfig:
    """Return the historical GSK3B Stage 8 validation target defaults."""

    return Stage8TargetConfig(
        target_id="gsk3b",
        target_name=DEFAULT_STAGE8_TARGET_NAME,
        gene_symbol=DEFAULT_STAGE8_GENE_SYMBOL,
        uniprot_id=DEFAULT_STAGE8_UNIPROT_ACCESSION,
        target_aliases=DEFAULT_STAGE8_TARGET_ALIASES,
        expected_residues=DEFAULT_STAGE8_EXPECTED_RESIDUES,
    )


def load_stage8_target_config(path: Path) -> Stage8TargetConfig:
    """Load a generic Stage 8 target configuration from JSON."""

    return Stage8TargetConfig.model_validate(json.loads(path.read_text(encoding="utf-8")))


class Stage8PreflightCheck(BaseModel):
    """One preflight check performed before scientific job creation."""

    name: str
    passed: bool
    failure_category: str | None = None
    message: str | None = None


class Stage8PreflightReport(BaseModel):
    """Preflight report for required Stage 8 local services and inputs."""

    passed: bool
    checked_at: datetime
    checks: list[Stage8PreflightCheck]


class Stage8Metrics(BaseModel):
    """Stage 8 technical and post-hoc validation metrics."""

    technical_success: bool = False
    scientific_validation_passed: bool = False
    stage_passed: bool = False
    relevant_paper: bool = False
    valid_target_attributed_residue_evidence: bool = False
    successful_structure_mapping: bool = False
    fpocket_candidate_count: int = 0
    matching_pocket_count: int = 0
    strict_acceptance_passed: bool = False
    rankable_geometric_match_count: int = 0
    geometric_validation_success: bool = False
    rankable_result: bool = False
    selected_result_id: str | None = None
    selected_pocket_kind: str | None = None
    selected_geometry_resolved: bool = False
    final_grid_point_count: int = 0
    docking_box_positive_finite: bool = False
    ligand_coordinate_use: bool = False
    no_absolute_paths_in_final_reports: bool = False
    post_hoc_validation_metrics: dict[str, Any] = Field(default_factory=dict)
    fallback_policy: RefinementFallbackAudit | None = None
    best_geometric_candidate_id: str | None = None
    best_geometric_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    best_geometric_precision: float | None = Field(default=None, ge=0.0, le=1.0)
    best_geometric_jaccard: float | None = Field(default=None, ge=0.0, le=1.0)
    best_geometric_acceptance_failure_reason: str | None = None
    failed_checks: list[str] = Field(default_factory=list)


class Stage8ValidationResult(BaseModel):
    """User-facing Stage 8 validation result."""

    exit_code: int
    stage_passed: bool
    report_directory: Path
    job_id: str | None = None
    outputs: dict[str, Path] = Field(default_factory=dict)
    preflight: Stage8PreflightReport
    metrics: Stage8Metrics | None = None


class Stage8ValidationError(PocketPlatformError):
    """Typed Stage 8 wrapper failure with a stable category."""

    def __init__(self, failure_kind: str, message: str) -> None:
        self.failure_kind = failure_kind
        super().__init__(f"{failure_kind}: {message}")


def run_stage8_end_to_end_validation(
    *,
    pdf_path: Path,
    structure_path: Path,
    report_directory: Path,
    target_config: Stage8TargetConfig | None = None,
    settings: AppSettings | None = None,
    preflight_runner: Callable[[Path, Path, Path, AppSettings], Stage8PreflightReport]
    | None = None,
    pipeline_factory: Callable[[PipelineDependencies], PipelineRunner] | None = None,
    llm_client: LLMClient | None = None,
) -> Stage8ValidationResult:
    """Run Stage 8 as a thin wrapper around the production pipeline."""

    resolved_settings = _stage8_settings(settings or AppSettings())
    resolved_target = target_config or gsk3b_stage8_target_config()
    _prepare_report_directory(report_directory)
    preflight = (preflight_runner or run_stage8_preflight)(
        pdf_path,
        structure_path,
        report_directory,
        resolved_settings,
    )
    _write_json(report_directory / "preflight.json", preflight.model_dump(mode="json"))
    if not preflight.passed:
        return Stage8ValidationResult(
            exit_code=1,
            stage_passed=False,
            report_directory=report_directory,
            outputs={"preflight": report_directory / "preflight.json"},
            preflight=preflight,
            metrics=None,
        )

    fallback_audits: list[RefinementFallbackAudit] = []
    client = llm_client or OllamaClient(resolved_settings.llm)
    deps = PipelineDependencies(
        settings=resolved_settings,
        llm_client=client,
        refine_literature=stage8_refinement_callback(
            settings=resolved_settings,
            llm_client=client,
            requested_target=resolved_target.target_name,
            target_aliases=resolved_target.target_aliases,
            fallback_audits=fallback_audits,
        ),
    )
    pipeline = (pipeline_factory or (lambda dependencies: AnalysisPipeline(dependencies)))(deps)
    request = AnalysisPipelineRequest(
        target_name=resolved_target.target_name,
        gene_symbol=resolved_target.gene_symbol,
        uniprot_id=resolved_target.uniprot_id,
        target_aliases=resolved_target.target_aliases,
        target_sequence=resolved_target.target_sequence,
        target_sequence_id=resolved_target.target_sequence_id,
        structure_file=InputFilePayload(
            filename=structure_path.name,
            content=structure_path.read_bytes(),
            artifact_id=_stage8_artifact_id(resolved_target, "structure"),
        ),
        paper_files=[
            InputFilePayload(
                filename=pdf_path.name,
                content=pdf_path.read_bytes(),
                artifact_id=_stage8_artifact_id(resolved_target, "paper"),
            )
        ],
    )
    result = pipeline.run(request)
    fallback_audits.extend(_fallback_audits_from_result(result))
    _write_job_docking_exports(result, resolved_settings)
    _write_pipeline_outputs(
        report_directory=report_directory,
        pipeline_result=result,
        fallback_audits=fallback_audits,
        target_config=resolved_target,
    )
    metrics = _stage8_metrics(
        pipeline_result=result,
        report_directory=report_directory,
        fallback_audits=fallback_audits,
        target_config=resolved_target,
    )
    _write_json(report_directory / "stage8_metrics.json", metrics.model_dump(mode="json"))
    _write_text(report_directory / "stage8_summary.md", _summary(metrics, result, resolved_target))
    return Stage8ValidationResult(
        exit_code=0 if metrics.stage_passed else 1,
        stage_passed=metrics.stage_passed,
        report_directory=report_directory,
        job_id=getattr(result, "job_id", None),
        outputs=_expected_outputs(report_directory),
        preflight=preflight,
        metrics=metrics,
    )


def run_stage8_preflight(
    pdf_path: Path,
    structure_path: Path,
    report_directory: Path,
    settings: AppSettings,
) -> Stage8PreflightReport:
    """Check required Stage 8 files and local services without creating a job."""

    checks = [
        _input_check("input_pdf", pdf_path, ".pdf"),
        _input_check("input_structure", structure_path, ".pdb"),
        _writable_directory_check("writable_report_directory", report_directory),
        _writable_directory_check("writable_job_root", settings.file_inputs.job_root_directory),
        _grobid_check(settings),
        _ollama_check(settings),
        _docker_command_check("docker_cli", [str(settings.fpocket.docker_executable_path), "info"]),
        _docker_command_check(
            "fpocket_docker_image",
            [
                str(settings.fpocket.docker_executable_path),
                "image",
                "inspect",
                settings.fpocket.docker_image,
            ],
        ),
        _docker_command_check(
            "fpocket_docker_help",
            [
                str(settings.fpocket.docker_executable_path),
                "run",
                "--rm",
                settings.fpocket.docker_image,
                "fpocket",
                "--help",
            ],
        ),
    ]
    return Stage8PreflightReport(
        passed=all(check.passed for check in checks),
        checked_at=datetime.now(UTC),
        checks=checks,
    )


def _stage8_artifact_id(target_config: Stage8TargetConfig, artifact_kind: str) -> str:
    return f"validation:{target_config.safe_target_id}:stage8:{artifact_kind}"


def stage8_refinement_callback(
    *,
    settings: AppSettings,
    llm_client: LLMClient,
    requested_target: str,
    target_aliases: list[str],
    fallback_audits: list[RefinementFallbackAudit],
) -> Callable[
    [list[Any], list[Any], list[LiteratureRefinementResult]],
    list[LiteratureRefinementResult],
]:
    """Build a pipeline refinement callback with explicit fallback policy."""

    def refine(
        grobid_results: list[Any],
        extractions: list[Any],
        attributed: list[LiteratureRefinementResult],
    ) -> list[LiteratureRefinementResult]:
        articles = {result.article.metadata.paper_id: result.article for result in grobid_results}
        attributed_by_article = {result.article_id: result for result in attributed}
        stage = LiteratureRefinementStage(llm_client=llm_client, settings=settings.llm)
        refined: list[LiteratureRefinementResult] = []
        for extraction in extractions:
            prior = attributed_by_article[extraction.article_id]
            try:
                llm_refinement = stage.refine(
                    requested_target=requested_target,
                    article=articles[extraction.article_id],
                    extraction=extraction,
                    accepted_mentions=prior.accepted_mentions,
                    rejected_mentions=prior.rejected_mentions,
                    target_aliases=target_aliases,
                )
            except LLMTimeoutError:
                selected, audit = apply_refinement_exception_fallback(
                    extraction=extraction,
                    attribution=prior,
                    refinement_stage_status="failed_timeout",
                    fallback_reason="refinement_timeout",
                    policy_name="stage8_deterministic_refinement_fallback",
                    fallback_source_stage="refinement",
                )
                fallback_audits.append(audit)
                refined.append(selected)
                continue
            selected, audit = apply_refinement_preservation_policy(
                llm_refinement=llm_refinement,
                extraction=extraction,
                attribution=prior,
                policy_name="stage8_target_attribution_preservation",
            )
            fallback_audits.append(audit)
            refined.append(selected)
        return refined

    return refine


def _stage8_settings(settings: AppSettings) -> AppSettings:
    return settings.model_copy(
        update={
            "fpocket": settings.fpocket.model_copy(update={"runner_mode": "docker"}),
            "llm": settings.llm.model_copy(
                update={
                    "provider_name": "ollama",
                    "base_url": settings.llm.base_url or "http://localhost:11434",
                }
            ),
        }
    )


def _input_check(name: str, path: Path, expected_suffix: str) -> Stage8PreflightCheck:
    try:
        if not path.exists():
            return Stage8PreflightCheck(
                name=name,
                passed=False,
                failure_category="missing_input",
                message=f"input file is missing: {path.name}",
            )
        if path.suffix.casefold() != expected_suffix:
            return Stage8PreflightCheck(
                name=name,
                passed=False,
                failure_category="invalid_extension",
                message=f"expected {expected_suffix} input, got {path.suffix}",
            )
        if path.stat().st_size == 0:
            return Stage8PreflightCheck(
                name=name,
                passed=False,
                failure_category="empty_input",
                message=f"input file is empty: {path.name}",
            )
    except OSError as error:
        return Stage8PreflightCheck(
            name=name,
            passed=False,
            failure_category="input_unreadable",
            message=str(error),
        )
    return Stage8PreflightCheck(name=name, passed=True)


def _writable_directory_check(name: str, path: Path) -> Stage8PreflightCheck:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".stage8_preflight.tmp"
        atomic_write_bytes(probe, b"ok")
        probe.unlink(missing_ok=True)
    except Exception as error:
        return Stage8PreflightCheck(
            name=name,
            passed=False,
            failure_category="directory_not_writable",
            message=str(error),
        )
    return Stage8PreflightCheck(name=name, passed=True)


def _grobid_check(settings: AppSettings) -> Stage8PreflightCheck:
    try:
        response = httpx.get(
            f"{settings.grobid.base_url.rstrip('/')}/api/isalive",
            timeout=settings.grobid.connect_timeout_seconds,
        )
    except httpx.RequestError as error:
        return Stage8PreflightCheck(
            name="grobid",
            passed=False,
            failure_category="grobid_unavailable",
            message=error.__class__.__name__,
        )
    return Stage8PreflightCheck(
        name="grobid",
        passed=200 <= response.status_code < 300,
        failure_category=None if 200 <= response.status_code < 300 else "grobid_unavailable",
        message=None if 200 <= response.status_code < 300 else f"HTTP {response.status_code}",
    )


def _ollama_check(settings: AppSettings) -> Stage8PreflightCheck:
    base_url = (settings.llm.base_url or "http://localhost:11434").rstrip("/")
    try:
        response = httpx.get(f"{base_url}/api/tags", timeout=settings.llm.timeout_seconds)
    except httpx.RequestError as error:
        return Stage8PreflightCheck(
            name="ollama_model",
            passed=False,
            failure_category="ollama_unavailable",
            message=error.__class__.__name__,
        )
    if response.status_code < 200 or response.status_code >= 300:
        return Stage8PreflightCheck(
            name="ollama_model",
            passed=False,
            failure_category="ollama_unavailable",
            message=f"HTTP {response.status_code}",
        )
    try:
        models = response.json().get("models", [])
    except ValueError:
        models = []
    names = {item.get("name") for item in models if isinstance(item, dict)}
    found = settings.llm.model_name in names
    return Stage8PreflightCheck(
        name="ollama_model",
        passed=found,
        failure_category=None if found else "ollama_model_missing",
        message=None if found else f"configured model is not available: {settings.llm.model_name}",
    )


def _docker_command_check(name: str, command: list[str]) -> Stage8PreflightCheck:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30,
            shell=False,
        )
    except FileNotFoundError:
        return Stage8PreflightCheck(
            name=name,
            passed=False,
            failure_category="docker_cli_unavailable",
            message="Docker CLI unavailable",
        )
    except subprocess.TimeoutExpired:
        return Stage8PreflightCheck(
            name=name,
            passed=False,
            failure_category="docker_timeout",
            message="Docker preflight command timed out",
        )
    return Stage8PreflightCheck(
        name=name,
        passed=completed.returncode == 0,
        failure_category=None if completed.returncode == 0 else "docker_preflight_failed",
        message=None if completed.returncode == 0 else f"return_code={completed.returncode}",
    )


def _write_pipeline_outputs(
    *,
    report_directory: Path,
    pipeline_result: Any,
    fallback_audits: list[RefinementFallbackAudit],
    target_config: Stage8TargetConfig,
) -> None:
    _write_json(
        report_directory / "pipeline_state.json",
        _pipeline_state_payload(pipeline_result, fallback_audits, target_config),
    )
    _write_json(report_directory / "job_manifest.json", _manifest_payload(pipeline_result))
    _write_json(
        report_directory / "complete_report.json",
        _complete_report_payload(pipeline_result),
    )
    _write_text(
        report_directory / "complete_report.md",
        _complete_report_markdown(pipeline_result, fallback_audits, target_config),
    )


def _pipeline_state_payload(
    pipeline_result: Any,
    fallback_audits: list[RefinementFallbackAudit],
    target_config: Stage8TargetConfig,
) -> dict[str, Any]:
    return {
        "job_id": getattr(pipeline_result, "job_id", None),
        "target": {
            "target_id": target_config.safe_target_id,
            "target_name": target_config.target_name,
            "gene_symbol": target_config.gene_symbol,
            "uniprot_id": target_config.uniprot_id,
            "target_aliases": target_config.target_aliases,
            "target_sequence_id": target_config.target_sequence_id,
            "post_hoc_expected_residue_count": len(target_config.expected_residues),
        },
        "stages": [
            _jsonable(stage)
            for stage in getattr(pipeline_result, "stages", [])
        ],
        "fallback_policy": [audit.model_dump(mode="json") for audit in fallback_audits],
        "selected_ranked_pocket": _jsonable(
            getattr(getattr(pipeline_result, "state", None), "selected_ranked_pocket", None)
        ),
        "match_audits": _jsonable(
            getattr(getattr(pipeline_result, "state", None), "match_audits", [])
        ),
        "match_results": _jsonable(
            getattr(getattr(pipeline_result, "state", None), "match_results", [])
        ),
        "ranking_explanations": _ranking_explanations(pipeline_result),
    }


def _manifest_payload(pipeline_result: Any) -> list[Any]:
    workspace = _workspace(pipeline_result)
    if workspace is None:
        return []
    return [artifact.model_dump(mode="json") for artifact in load_manifest(workspace.job_directory)]


def _complete_report_payload(pipeline_result: Any) -> Any:
    report = getattr(pipeline_result, "report", None)
    if report is None:
        return {"status": "missing_complete_report"}
    return _jsonable(report)


def _complete_report_markdown(
    pipeline_result: Any,
    fallback_audits: list[RefinementFallbackAudit],
    target_config: Stage8TargetConfig,
) -> str:
    report = getattr(pipeline_result, "report", None)
    selected = getattr(getattr(pipeline_result, "state", None), "selected_ranked_pocket", None)
    lines = [
        f"# {target_config.target_name} Stage 8 Complete Report",
        "",
        f"- Job ID: {getattr(pipeline_result, 'job_id', None) or 'none'}",
        f"- Target ID: {target_config.safe_target_id}",
        f"- Gene symbol: {target_config.gene_symbol or 'not provided'}",
        f"- UniProt accession: {target_config.uniprot_id or 'not provided'}",
        f"- Complete report present: {'yes' if report is not None else 'no'}",
        f"- Selected result: {getattr(selected, 'pocket_id', None) or 'none'}",
        f"- Selected kind: {getattr(selected, 'pocket_kind', None) or 'none'}",
        (
            "- Fallback invoked: "
            f"{'yes' if any(a.fallback_policy_invoked for a in fallback_audits) else 'no'}"
        ),
        "",
        "Ranking scores are scores, not probabilities.",
        "Bound ligands were not used for production ranking.",
    ]
    return "\n".join(lines) + "\n"


def _stage8_metrics(
    *,
    pipeline_result: Any,
    report_directory: Path,
    fallback_audits: list[RefinementFallbackAudit],
    target_config: Stage8TargetConfig,
) -> Stage8Metrics:
    stages = list(getattr(pipeline_result, "stages", []))
    state = getattr(pipeline_result, "state", None)
    report = getattr(pipeline_result, "report", None)
    technical_success = bool(stages) and all(
        getattr(stage, "status", None) == "succeeded" for stage in stages
    )
    relevant_paper = any(
        getattr(item, "is_relevant", False)
        for item in getattr(state, "relevance_results", [])
    )
    refined = getattr(state, "refinement_results", [])
    accepted_mentions = [
        mention for result in refined for mention in getattr(result, "accepted_mentions", [])
    ]
    mapping = getattr(state, "sequence_mapping", None)
    fpocket_execution = getattr(state, "fpocket_execution", None)
    candidates = (
        getattr(getattr(fpocket_execution, "run_result", None), "candidates", [])
        if fpocket_execution is not None
        else []
    )
    match_audits = getattr(state, "match_audits", [])
    accepted_matches = [audit for audit in match_audits if getattr(audit, "accepted", False)]
    rankable_geometric_matches = _rankable_geometric_audits(match_audits)
    best_geometric = _best_geometric_audit(match_audits)
    ranking = getattr(state, "ranking_result", None)
    ranked = list(getattr(ranking, "ranked_pockets", [])) if ranking is not None else []
    selected = getattr(state, "selected_ranked_pocket", None)
    grid = getattr(state, "grid_audit", None)
    final_points = list(getattr(getattr(grid, "result", None), "points", [])) if grid else []
    docking_box_positive = _docking_box_positive(final_points)
    post_hoc = _post_hoc_metrics(accepted_mentions, target_config.expected_residues)
    no_abs_paths = not _contains_absolute_path(
        [
            _read_text_if_exists(report_directory / name)
            for name in (
                "pipeline_state.json",
                "job_manifest.json",
                "complete_report.json",
                "complete_report.md",
            )
        ]
    )
    failed = _failed_checks(
        technical_success=technical_success,
        relevant_paper=relevant_paper,
        accepted_mentions=accepted_mentions,
        mapping=mapping,
        candidates=candidates,
        accepted_matches=accepted_matches,
        ranked=ranked,
        selected=selected,
        final_points=final_points,
        docking_box_positive=docking_box_positive,
        no_abs_paths=no_abs_paths,
        post_hoc=post_hoc,
        report=report,
    )
    scientific_passed = not failed
    return Stage8Metrics(
        technical_success=technical_success,
        scientific_validation_passed=scientific_passed,
        stage_passed=technical_success and scientific_passed,
        relevant_paper=relevant_paper,
        valid_target_attributed_residue_evidence=bool(accepted_mentions),
        successful_structure_mapping=_mapping_successful(mapping),
        fpocket_candidate_count=len(candidates),
        matching_pocket_count=len(accepted_matches),
        strict_acceptance_passed=bool(accepted_matches),
        rankable_geometric_match_count=len(rankable_geometric_matches),
        geometric_validation_success=bool(
            rankable_geometric_matches
            and ranked
            and selected
            and final_points
            and docking_box_positive
        ),
        rankable_result=bool(ranked),
        selected_result_id=getattr(selected, "pocket_id", None),
        selected_pocket_kind=getattr(selected, "pocket_kind", None),
        selected_geometry_resolved=bool(selected and final_points),
        final_grid_point_count=len(final_points),
        docking_box_positive_finite=docking_box_positive,
        ligand_coordinate_use=False,
        no_absolute_paths_in_final_reports=no_abs_paths,
        post_hoc_validation_metrics=post_hoc,
        fallback_policy=fallback_audits[-1] if fallback_audits else None,
        best_geometric_candidate_id=(
            getattr(best_geometric.match_result.fpocket_candidate, "candidate_id", None)
            if best_geometric is not None
            else None
        ),
        best_geometric_recall=(
            best_geometric.match_result.metrics.literature_recall
            if best_geometric is not None
            else None
        ),
        best_geometric_precision=(
            best_geometric.match_result.metrics.candidate_precision
            if best_geometric is not None
            else None
        ),
        best_geometric_jaccard=(
            best_geometric.match_result.metrics.jaccard_similarity
            if best_geometric is not None
            else None
        ),
        best_geometric_acceptance_failure_reason=(
            None
            if best_geometric is None or best_geometric.accepted
            else best_geometric.rejection_reason
        ),
        failed_checks=failed,
    )


def _failed_checks(
    *,
    technical_success: bool,
    relevant_paper: bool,
    accepted_mentions: list[Any],
    mapping: Any,
    candidates: list[Any],
    accepted_matches: list[Any],
    ranked: list[Any],
    selected: Any,
    final_points: list[Any],
    docking_box_positive: bool,
    no_abs_paths: bool,
    post_hoc: dict[str, Any],
    report: Any,
) -> list[str]:
    failed: list[str] = []
    if not technical_success:
        failed.append("technical_execution_failed")
    if report is None:
        failed.append("complete_report_missing")
    if not relevant_paper:
        failed.append("relevant_paper_missing")
    if not accepted_mentions:
        failed.append("target_attributed_residue_evidence_missing")
    if not _mapping_successful(mapping):
        failed.append("structure_mapping_failed")
    if not candidates:
        failed.append("fpocket_candidates_missing")
    if not accepted_matches:
        failed.append("matching_pocket_missing")
    if not ranked:
        failed.append("rankable_result_missing")
    if selected is None:
        failed.append("selected_result_missing")
    top_recall = post_hoc.get("top_unique_residue_recall")
    if top_recall is not None and top_recall < 0.75:
        failed.append("top_unique_residue_recall_below_0.75")
    if not final_points:
        failed.append("empty_final_grid")
    if not docking_box_positive:
        failed.append("docking_box_not_positive_finite")
    if not no_abs_paths:
        failed.append("absolute_path_in_final_reports")
    return failed


def _post_hoc_metrics(
    accepted_mentions: list[Any],
    expected_residues: tuple[str, ...],
) -> dict[str, Any]:
    observed = {getattr(mention, "source_notation", "") for mention in accepted_mentions}
    expected = set(expected_residues)
    recall = (len(observed & expected) / len(expected)) if expected else None
    return {
        "label": "post_hoc_validation_metrics",
        "status": "configured" if expected else "not_configured",
        "expected_residue_count": len(expected),
        "observed_expected_residue_count": len(observed & expected),
        "top_unique_residue_recall": recall,
        "expected_residues": sorted(expected),
    }


def _best_geometric_audit(match_audits: list[Any]) -> Any | None:
    contact_bearing = _rankable_geometric_audits(match_audits)
    if not contact_bearing:
        return None
    return sorted(
        contact_bearing,
        key=lambda audit: (
            -(audit.match_result.metrics.literature_recall or 0.0),
            -(audit.match_result.metrics.candidate_precision or 0.0),
            -(audit.match_result.metrics.jaccard_similarity or 0.0),
            audit.match_result.fpocket_candidate.candidate_id,
        ),
    )[0]


def _rankable_geometric_audits(match_audits: list[Any]) -> list[Any]:
    """Return candidate audits with measurable literature-residue contact evidence."""

    return [
        audit
        for audit in match_audits
        if getattr(
            getattr(getattr(audit, "match_result", None), "metrics", None),
            "matched_literature_residue_count",
            0,
        )
        > 0
    ]


def _mapping_successful(mapping: Any) -> bool:
    if mapping is None:
        return False
    mapping_result = getattr(mapping, "mapping_result", None)
    residue_mappings = getattr(mapping_result, "residue_mappings", [])
    return bool(residue_mappings)


def _docking_box_positive(points: list[Any]) -> bool:
    try:
        coordinates = [point.coordinate for point in points]
        docking_box_from_grid_points(
            cast(list[AtomCoordinate], coordinates),
            grid_spacing_angstrom=1.5,
        )
    except Exception:
        return False
    return True


def _write_job_docking_exports(pipeline_result: Any, settings: AppSettings) -> None:
    state = getattr(pipeline_result, "state", None)
    workspace = _workspace(pipeline_result)
    grid = getattr(state, "grid_audit", None) if state is not None else None
    if workspace is None or grid is None:
        return
    if state is None:
        return
    points = [point.coordinate for point in grid.result.points]
    try:
        box = docking_box_from_grid_points(
            points,
            grid_spacing_angstrom=settings.grid.grid_spacing_angstrom,
        )
    except ValueError:
        return
    _write_job_artifact(
        workspace,
        "grid/docking_box.json",
        json.dumps(box.model_dump(mode="json"), indent=2, sort_keys=True).encode("utf-8"),
        "json",
        "grid:docking_box",
        "Stage 8 docking box derived from frozen final grid points",
    )
    _write_job_artifact(
        workspace,
        "grid/vina.conf",
        _vina_conf(box).encode("utf-8"),
        "text",
        "grid:vina_conf",
        "Stage 8 Vina config derived from frozen final grid points",
    )
    # Ensure normal grid exports exist when the production pipeline used custom test hooks.
    if not getattr(state, "grid_exports", []):
        state.grid_exports = [
            export_grid_xyz(job_directory=workspace.job_directory, grid=grid.result),
            export_grid_pdb(job_directory=workspace.job_directory, grid=grid.result),
            export_grid_csv(job_directory=workspace.job_directory, grid=grid.result),
        ]


def _write_job_artifact(
    workspace: JobWorkspace,
    relative_path: str,
    content: bytes,
    artifact_type: str,
    artifact_id: str,
    provenance: str,
) -> FileArtifact:
    destination = workspace.job_directory / relative_path
    atomic_write_bytes(destination, content)
    artifact = create_file_artifact(
        job_directory=workspace.job_directory,
        saved_path=destination,
        artifact_type=artifact_type,
        provenance=provenance,
        artifact_id=artifact_id,
        sha256=sha256_bytes(content),
        generated_by="pocket_platform.validation.stage8",
    )
    add_artifact_to_manifest(workspace.job_directory, artifact)
    return artifact


def _vina_conf(box: Any) -> str:
    return (
        f"center_x = {box.center_x:.6f}\n"
        f"center_y = {box.center_y:.6f}\n"
        f"center_z = {box.center_z:.6f}\n"
        f"size_x = {box.size_x:.6f}\n"
        f"size_y = {box.size_y:.6f}\n"
        f"size_z = {box.size_z:.6f}\n"
    )


def _workspace(pipeline_result: Any) -> JobWorkspace | None:
    state = getattr(pipeline_result, "state", None)
    registered = getattr(state, "registered_inputs", None)
    return getattr(registered, "workspace", None)


def _ranking_explanations(pipeline_result: Any) -> list[dict[str, Any]]:
    ranking = getattr(getattr(pipeline_result, "state", None), "ranking_result", None)
    ranked = getattr(ranking, "ranked_pockets", []) if ranking is not None else []
    return [
        {
            "pocket_id": ranked_pocket.pocket_id,
            "pocket_kind": ranked_pocket.pocket_kind,
            "ranking_score": ranked_pocket.ranking_score,
            "score_label": ranked_pocket.score_label,
            "explanation": ranked_pocket.explanation,
        }
        for ranked_pocket in ranked
    ]


def _fallback_audits_from_result(pipeline_result: Any) -> list[RefinementFallbackAudit]:
    state = getattr(pipeline_result, "state", None)
    raw = [
        getattr(state, "refinement_policy", None),
        getattr(state, "fallback_audit", None),
        getattr(pipeline_result, "stage8_extra_fallback", None),
    ]
    audits: list[RefinementFallbackAudit] = []
    for item in raw:
        if item is None:
            continue
        if isinstance(item, RefinementFallbackAudit):
            audits.append(item)
            continue
        if isinstance(item, list):
            audits.extend(
                audit for audit in item if isinstance(audit, RefinementFallbackAudit)
            )
    return audits


def _prepare_report_directory(report_directory: Path) -> None:
    report_directory.mkdir(parents=True, exist_ok=True)
    for name in REQUIRED_OUTPUT_NAMES:
        (report_directory / name).unlink(missing_ok=True)


def _expected_outputs(report_directory: Path) -> dict[str, Path]:
    return {Path(name).stem: report_directory / name for name in REQUIRED_OUTPUT_NAMES}


def _format_optional_metric(value: float | None) -> str:
    return "missing" if value is None else f"{value:.3f}"


def _summary(
    metrics: Stage8Metrics,
    pipeline_result: Any,
    target_config: Stage8TargetConfig,
) -> str:
    post_hoc_recall = metrics.post_hoc_validation_metrics.get("top_unique_residue_recall")
    post_hoc_recall_text = (
        "not configured" if post_hoc_recall is None else f"{post_hoc_recall:.3f}"
    )
    lines = [
        f"# {target_config.target_name} Stage 8 End-to-End Validation",
        "",
        f"- Target ID: {target_config.safe_target_id}",
        f"- Gene symbol: {target_config.gene_symbol or 'not provided'}",
        f"- UniProt accession: {target_config.uniprot_id or 'not provided'}",
        f"- Technical success: {'yes' if metrics.technical_success else 'no'}",
        (
            "- Scientific validation passed: "
            f"{'yes' if metrics.scientific_validation_passed else 'no'}"
        ),
        f"- Stage 8 passed: {'yes' if metrics.stage_passed else 'no'}",
        f"- Job ID: {getattr(pipeline_result, 'job_id', None) or 'none'}",
        f"- Relevant paper: {'yes' if metrics.relevant_paper else 'no'}",
        f"- Fpocket candidates: {metrics.fpocket_candidate_count}",
        f"- Strict accepted matches: {metrics.matching_pocket_count}",
        f"- Strict acceptance passed: {'yes' if metrics.strict_acceptance_passed else 'no'}",
        f"- Rankable geometric matches: {metrics.rankable_geometric_match_count}",
        (
            "- Geometric validation success: "
            f"{'yes' if metrics.geometric_validation_success else 'no'}"
        ),
        f"- Best geometric candidate: {metrics.best_geometric_candidate_id or 'none'}",
        f"- Best geometric recall: {_format_optional_metric(metrics.best_geometric_recall)}",
        f"- Best geometric precision: {_format_optional_metric(metrics.best_geometric_precision)}",
        f"- Best geometric Jaccard: {_format_optional_metric(metrics.best_geometric_jaccard)}",
        (
            "- Best geometric acceptance failure: "
            f"{metrics.best_geometric_acceptance_failure_reason or 'none'}"
        ),
        f"- Selected result: {metrics.selected_result_id or 'none'}",
        f"- Selected kind: {metrics.selected_pocket_kind or 'none'}",
        f"- Final grid points: {metrics.final_grid_point_count}",
        f"- Top unique-residue recall: {post_hoc_recall_text}",
        f"- Ligand-coordinate use: {'yes' if metrics.ligand_coordinate_use else 'no'}",
        "",
        "## Failed Checks",
        *([f"- {item}" for item in metrics.failed_checks] or ["- None"]),
        "",
        "Ranking scores are scores, not probabilities.",
        "Bound ligands were not used for production ranking.",
    ]
    return "\n".join(lines) + "\n"


def _write_json(path: Path, payload: Any) -> None:
    atomic_write_bytes(
        path,
        json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"),
    )


def _write_text(path: Path, content: str) -> None:
    atomic_write_bytes(path, content.encode("utf-8"))


def _read_text_if_exists(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _contains_absolute_path(values: list[str]) -> bool:
    return any("C:\\" in value or "C:/" in value for value in values)


def _jsonable(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if hasattr(value, "__dict__"):
        return {
            str(key): _jsonable(item)
            for key, item in vars(value).items()
            if not str(key).startswith("_")
        }
    return value


def finite_positive_dimensions(payload: dict[str, Any]) -> bool:
    """Validate docking-box dimensions for validation reports."""

    return all(
        isinstance(payload.get(name), int | float)
        and math.isfinite(float(payload[name]))
        and float(payload[name]) > 0.0
        for name in ("size_x", "size_y", "size_z")
    )


def selection_from_ranked(selected: Any, component_ids: list[str]) -> RankedPocketSelection:
    """Convert a ranked pocket object to the validation selected-pocket adapter."""

    return RankedPocketSelection(
        result_id=selected.pocket_id,
        pocket_kind=selected.pocket_kind,
        source_component_ids=component_ids,
        ranking_score=selected.ranking_score,
        score_label=selected.score_label,
    )
