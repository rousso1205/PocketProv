"""Multi-paper literature ingestion for isolated publication case studies.

This module runs only the PDF-to-structured-article preparation layer for a
publication case study. It validates configured PDFs, calls the existing GROBID
client independently for each article, parses/cleans through the production
literature stack via that client, and writes article-level provenance under the
case-study root. It does not extract residues, call an LLM, map structures, run
Fpocket, rank candidates, generate grids, or perform retrospective validation.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, ValidationError, model_validator

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import PocketPlatformError
from pocket_platform.jobs.artifacts import sha256_bytes
from pocket_platform.jobs.manager import JobManager
from pocket_platform.literature.grobid_client import GrobidClient, GrobidParseResult
from pocket_platform.schemas.common import FileArtifact
from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig

ArticleProcessingStatus = Literal["succeeded", "failed"]
StepStatus = Literal["not_started", "succeeded", "failed"]


class GrobidProcessor(Protocol):
    """Minimal interface shared by the real and fixture-backed GROBID clients."""

    def process_pdf(self, job_id: str, pdf_artifact: FileArtifact) -> GrobidParseResult:
        """Process one registered PDF artifact."""


class CaseStudyLiteratureIngestionError(RuntimeError):
    """Raised when the publication literature layer cannot run technically."""


class CaseStudyArticleRecord(BaseModel):
    """Article-level provenance and parse metadata for one configured PDF."""

    article_id: str
    configured_path: str
    original_filename: str
    source_pdf_sha256: str | None = None
    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    doi: str | None = None
    publication_year: int | None = None
    parse_status: ArticleProcessingStatus
    grobid_status: StepStatus
    cleaned_text_status: StepStatus
    parsed_section_count: int = Field(ge=0)
    section_names: list[str] = Field(default_factory=list)
    abstract_available: bool | None = None
    figure_caption_count: int | None = None
    table_caption_count: int | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    raw_tei_path: str | None = None
    cleaned_text_path: str | None = None

    @model_validator(mode="after")
    def _paths_must_be_relative(self) -> CaseStudyArticleRecord:
        for value in (self.configured_path, self.raw_tei_path, self.cleaned_text_path):
            if value and _looks_absolute(value):
                raise ValueError("article paths must be relative")
        return self


class CaseStudyLiteratureSummary(BaseModel):
    """Aggregate multi-paper literature ingestion statistics."""

    target_id: str
    requested_structure: str
    generated_at: str
    pdfs_configured: int = Field(ge=0)
    pdfs_found: int = Field(ge=0)
    pdfs_successfully_parsed: int = Field(ge=0)
    pdfs_failed: int = Field(ge=0)
    grobid_success_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    total_parsed_sections: int = Field(ge=0)
    mean_sections_per_successfully_parsed_article: float | None = Field(default=None, ge=0.0)
    total_figure_captions: int | None = None
    total_table_captions: int | None = None
    article_ids: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CaseStudyLiteratureRunResult(BaseModel):
    """Complete result from publication case-study literature ingestion."""

    case_study_root: Path
    literature_root: Path
    articles: list[CaseStudyArticleRecord]
    summary: CaseStudyLiteratureSummary


def run_case_study_literature_ingestion(
    *,
    config_path: Path,
    settings: AppSettings | None = None,
    grobid_client: GrobidProcessor | None = None,
    generated_at: str | None = None,
    overwrite: bool = False,
) -> CaseStudyLiteratureRunResult:
    """Process configured case-study PDFs independently through GROBID."""

    config = _load_config(config_path)
    case_root = config_path.parent
    literature_root = case_root / "literature"
    raw_tei_dir = literature_root / "raw_tei"
    cleaned_dir = literature_root / "cleaned"
    _prepare_literature_root(literature_root, overwrite)
    raw_tei_dir.mkdir(parents=True, exist_ok=True)
    cleaned_dir.mkdir(parents=True, exist_ok=True)

    resolved_settings = settings or AppSettings()
    job_manager = JobManager(resolved_settings)
    workspace = job_manager.create_job()
    processor = grobid_client or GrobidClient(resolved_settings, job_manager)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()

    articles = [
        _process_configured_pdf(
            config=config,
            case_root=case_root,
            raw_tei_dir=raw_tei_dir,
            cleaned_dir=cleaned_dir,
            job_manager=job_manager,
            job_id=workspace.job_id,
            processor=processor,
            configured_path=configured_path,
            index=index,
        )
        for index, configured_path in enumerate(config.configured_literature_files(), start=1)
    ]
    summary = _summary(config, articles, timestamp)
    _write_json(literature_root / "literature_articles.json", {"articles": articles})
    _write_json(literature_root / "literature_processing_summary.json", summary)
    return CaseStudyLiteratureRunResult(
        case_study_root=case_root,
        literature_root=literature_root,
        articles=articles,
        summary=summary,
    )


def _process_configured_pdf(
    *,
    config: PublicationCaseStudyConfig,
    case_root: Path,
    raw_tei_dir: Path,
    cleaned_dir: Path,
    job_manager: JobManager,
    job_id: str,
    processor: GrobidProcessor,
    configured_path: str,
    index: int,
) -> CaseStudyArticleRecord:
    article_id = f"{config.case_study_id}-article-{index:04d}"
    source_path = case_root / configured_path
    original_filename = Path(configured_path).name
    if source_path.suffix.lower() != ".pdf":
        return _failed_record(
            article_id=article_id,
            configured_path=configured_path,
            original_filename=original_filename,
            error="configured literature input is not a PDF",
        )
    if not source_path.exists():
        return _failed_record(
            article_id=article_id,
            configured_path=configured_path,
            original_filename=original_filename,
            error="configured PDF is missing",
        )

    pdf_bytes = source_path.read_bytes()
    checksum = sha256_bytes(pdf_bytes)
    try:
        artifact = job_manager.save_input_file(
            job_id,
            original_filename,
            pdf_bytes,
            provenance=f"publication case-study input {article_id}",
            artifact_id=f"publication:{config.case_study_id}:{article_id}:source_pdf",
        )
        result = processor.process_pdf(job_id, artifact)
        raw_tei_path = raw_tei_dir / f"{article_id}.tei.xml"
        cleaned_text_path = cleaned_dir / f"{article_id}.cleaned.txt"
        _copy_job_artifact(job_manager, job_id, result.raw_tei_artifact, raw_tei_path)
        _copy_job_artifact(job_manager, job_id, result.cleaned_text_artifact, cleaned_text_path)
    except (OSError, PocketPlatformError, ValueError) as error:
        return _failed_record(
            article_id=article_id,
            configured_path=configured_path,
            original_filename=original_filename,
            checksum=checksum,
            error=_safe_error(error),
            grobid_status="failed",
        )

    article = result.article
    sections = article.sections
    return CaseStudyArticleRecord(
        article_id=article_id,
        configured_path=configured_path,
        original_filename=original_filename,
        source_pdf_sha256=checksum,
        title=article.metadata.title,
        authors=article.metadata.authors,
        doi=article.metadata.doi,
        publication_year=article.metadata.year,
        parse_status="succeeded",
        grobid_status="succeeded",
        cleaned_text_status="succeeded",
        parsed_section_count=len(sections),
        section_names=[section.title for section in sections],
        abstract_available=any(section.section_type == "abstract" for section in sections),
        figure_caption_count=sum(
            1 for section in sections if section.section_type == "figure_caption"
        ),
        table_caption_count=sum(
            1 for section in sections if section.section_type == "table_caption"
        ),
        warnings=[warning.code for warning in result.warnings],
        errors=[],
        raw_tei_path=_relative_case_path(raw_tei_path, case_root),
        cleaned_text_path=_relative_case_path(cleaned_text_path, case_root),
    )


def _failed_record(
    *,
    article_id: str,
    configured_path: str,
    original_filename: str,
    error: str,
    checksum: str | None = None,
    grobid_status: StepStatus = "not_started",
) -> CaseStudyArticleRecord:
    return CaseStudyArticleRecord(
        article_id=article_id,
        configured_path=configured_path,
        original_filename=original_filename,
        source_pdf_sha256=checksum,
        parse_status="failed",
        grobid_status=grobid_status,
        cleaned_text_status="not_started",
        parsed_section_count=0,
        section_names=[],
        abstract_available=None,
        figure_caption_count=None,
        table_caption_count=None,
        warnings=[],
        errors=[error],
    )


def _summary(
    config: PublicationCaseStudyConfig,
    articles: list[CaseStudyArticleRecord],
    generated_at: str,
) -> CaseStudyLiteratureSummary:
    found = sum(1 for item in articles if item.source_pdf_sha256 is not None)
    succeeded = [item for item in articles if item.parse_status == "succeeded"]
    failed_count = len(articles) - len(succeeded)
    total_sections = sum(item.parsed_section_count for item in succeeded)
    total_figures = _sum_optional(item.figure_caption_count for item in succeeded)
    total_tables = _sum_optional(item.table_caption_count for item in succeeded)
    warnings: list[str] = []
    if failed_count:
        warnings.append("one_or_more_configured_pdfs_failed")
    return CaseStudyLiteratureSummary(
        target_id=config.case_study_id,
        requested_structure=config.requested_pdb,
        generated_at=generated_at,
        pdfs_configured=len(articles),
        pdfs_found=found,
        pdfs_successfully_parsed=len(succeeded),
        pdfs_failed=failed_count,
        grobid_success_rate=(len(succeeded) / len(articles) if articles else None),
        total_parsed_sections=total_sections,
        mean_sections_per_successfully_parsed_article=(
            total_sections / len(succeeded) if succeeded else None
        ),
        total_figure_captions=total_figures,
        total_table_captions=total_tables,
        article_ids=[item.article_id for item in articles],
        warnings=warnings,
    )


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return PublicationCaseStudyConfig.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        msg = f"could not load case-study config: {path}"
        raise CaseStudyLiteratureIngestionError(msg) from error


def _copy_job_artifact(
    job_manager: JobManager,
    job_id: str,
    artifact: FileArtifact,
    destination: Path,
) -> None:
    workspace = job_manager.require_job(job_id)
    if artifact.path.is_absolute():
        raise CaseStudyLiteratureIngestionError("GROBID artifact path is absolute")
    source = (workspace.job_directory / artifact.path).resolve()
    try:
        source.relative_to(workspace.job_directory.resolve())
    except ValueError as error:
        raise CaseStudyLiteratureIngestionError("GROBID artifact path escapes job root") from error
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.tmp")
    shutil.copyfile(source, temporary)
    temporary.replace(destination)


def _prepare_literature_root(literature_root: Path, overwrite: bool) -> None:
    if literature_root.exists() and not overwrite:
        raise CaseStudyLiteratureIngestionError(
            f"literature output directory already exists: {literature_root}"
        )
    if overwrite and literature_root.exists():
        for relative in (
            Path("literature_articles.json"),
            Path("literature_processing_summary.json"),
        ):
            path = literature_root / relative
            if path.exists():
                path.unlink()
        for directory_name in ("raw_tei", "cleaned"):
            directory = literature_root / directory_name
            if directory.exists():
                shutil.rmtree(directory)
    literature_root.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, payload: BaseModel | dict[str, Any]) -> None:
    if isinstance(payload, BaseModel):
        data = payload.model_dump(mode="json")
    else:
        data = {
            key: [
                item.model_dump(mode="json") if isinstance(item, BaseModel) else item
                for item in value
            ]
            if isinstance(value, list)
            else value
            for key, value in payload.items()
        }
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if _looks_absolute(text):
        raise CaseStudyLiteratureIngestionError("refusing to write absolute paths")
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


def _relative_case_path(path: Path, case_root: Path) -> str:
    return path.relative_to(case_root).as_posix()


def _sum_optional(values: Iterable[int | None]) -> int | None:
    realized = list(values)
    if any(value is None for value in realized):
        return None
    return sum(value for value in realized if value is not None)


def _safe_error(error: BaseException) -> str:
    """Return an audit-safe error summary without embedding local paths."""

    return type(error).__name__


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
