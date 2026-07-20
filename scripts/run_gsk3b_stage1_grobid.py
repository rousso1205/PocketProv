"""Run Stage 1 GSK3B PDF parsing validation through local GROBID only."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pydantic import BaseModel, Field  # noqa: E402

from pocket_platform.config import AppSettings  # noqa: E402
from pocket_platform.jobs.artifacts import atomic_write_bytes  # noqa: E402
from pocket_platform.jobs.manager import JobManager, JobWorkspace  # noqa: E402
from pocket_platform.literature.article_cleaner import cleaned_text_bytes  # noqa: E402
from pocket_platform.literature.grobid_client import (  # noqa: E402
    GrobidClient,
    GrobidParseResult,
)
from pocket_platform.schemas.common import FileArtifact, WarningRecord  # noqa: E402
from pocket_platform.schemas.literature import StructuredArticle  # noqa: E402

DEFAULT_INPUT_PDF = Path("data/validation/gsk3b/input/gsk3b_morin_paper.pdf")
DEFAULT_REPORT_DIR = Path("data/validation/gsk3b/reports/stage1")
VALIDATION_TOKENS = (
    "GSK3B",
    "DAPK1",
    "morin",
    "Lys85",
    "Asp133",
    "Val135",
    "Asn64",
    "C-4'",
)


class GrobidClientFactory(Protocol):
    """Factory protocol for real or fixture-backed GROBID clients."""

    def __call__(self, settings: AppSettings, job_manager: JobManager) -> GrobidClient:
        """Return a client exposing `process_pdf(job_id, pdf_artifact)`."""


class Stage1ValidationResult(BaseModel):
    """User-facing Stage 1 validation outputs and job provenance."""

    job_id: str
    input_pdf_artifact: FileArtifact
    raw_tei_report_path: Path
    cleaned_article_report_path: Path
    structured_article_report_path: Path
    summary_report_path: Path
    source_artifact_paths: dict[str, Path] = Field(default_factory=dict)


def run_stage1_gsk3b_grobid(
    *,
    input_pdf: Path = DEFAULT_INPUT_PDF,
    report_directory: Path = DEFAULT_REPORT_DIR,
    settings: AppSettings | None = None,
    grobid_client_factory: GrobidClientFactory | None = None,
) -> Stage1ValidationResult:
    """Run real Stage 1 GROBID parsing and write fixed validation report copies."""

    resolved_settings = settings or AppSettings()
    job_manager = JobManager(resolved_settings)
    workspace = job_manager.create_job()
    pdf_artifact = job_manager.save_input_file(
        workspace.job_id,
        input_pdf.name,
        input_pdf.read_bytes(),
        provenance=f"GSK3B Stage 1 validation input {input_pdf.as_posix()}",
    )
    factory = grobid_client_factory or _default_grobid_client_factory
    client = factory(resolved_settings, job_manager)
    result = client.process_pdf(workspace.job_id, pdf_artifact)
    return write_stage1_reports(
        workspace=workspace,
        pdf_artifact=pdf_artifact,
        grobid_result=result,
        report_directory=report_directory,
    )


def write_stage1_reports(
    *,
    workspace: JobWorkspace,
    pdf_artifact: FileArtifact,
    grobid_result: GrobidParseResult,
    report_directory: Path,
) -> Stage1ValidationResult:
    """Write raw TEI, cleaned text, structured JSON, and summary report copies."""

    report_directory.mkdir(parents=True, exist_ok=True)
    raw_tei_path = report_directory / "raw_tei.xml"
    cleaned_path = report_directory / "cleaned_article.txt"
    structured_path = report_directory / "structured_article.json"
    summary_path = report_directory / "stage1_summary.md"

    raw_tei_source = _resolve_job_relative_path(workspace, grobid_result.raw_tei_artifact)
    atomic_write_bytes(raw_tei_path, raw_tei_source.read_bytes())
    atomic_write_bytes(cleaned_path, cleaned_text_bytes(grobid_result.article))
    atomic_write_bytes(
        structured_path,
        grobid_result.article.model_dump_json(indent=2).encode("utf-8"),
    )
    summary = build_stage1_summary(
        job_id=workspace.job_id,
        article=grobid_result.article,
        warnings=grobid_result.warnings,
        output_paths={
            "raw_tei": raw_tei_path,
            "cleaned_article": cleaned_path,
            "structured_article": structured_path,
        },
        source_artifact_paths={
            "input_pdf": pdf_artifact.path,
            "raw_tei": grobid_result.raw_tei_artifact.path,
            "cleaned_article": grobid_result.cleaned_text_artifact.path,
        },
    )
    atomic_write_bytes(summary_path, summary.encode("utf-8"))

    return Stage1ValidationResult(
        job_id=workspace.job_id,
        input_pdf_artifact=pdf_artifact,
        raw_tei_report_path=raw_tei_path,
        cleaned_article_report_path=cleaned_path,
        structured_article_report_path=structured_path,
        summary_report_path=summary_path,
        source_artifact_paths={
            "input_pdf": pdf_artifact.path,
            "raw_tei": grobid_result.raw_tei_artifact.path,
            "cleaned_article": grobid_result.cleaned_text_artifact.path,
        },
    )


def build_stage1_summary(
    *,
    job_id: str,
    article: StructuredArticle,
    warnings: list[WarningRecord],
    output_paths: dict[str, Path],
    source_artifact_paths: dict[str, Path],
) -> str:
    """Build a concise non-scientific parsing summary for human audit."""

    sections = article.sections
    paragraph_count = sum(_paragraph_count(section.text) for section in sections)
    figure_caption_count = sum(
        1 for section in sections if section.section_type == "figure_caption"
    )
    table_caption_count = sum(1 for section in sections if section.section_type == "table_caption")
    excluded_sections = [
        warning.message
        for warning in warnings
        if warning.code == "excluded_literature_section"
    ]
    article_text = "\n\n".join(
        [article.metadata.title or "", *[section.text for section in article.sections]]
    )

    lines = [
        "# GSK3B Stage 1 GROBID Validation",
        "",
        f"- Job ID: `{job_id}`",
        f"- Title: {article.metadata.title or 'None'}",
        f"- Abstract: {'present' if _abstract_present(article) else 'absent'}",
        f"- Number of sections: {len(sections)}",
        f"- Paragraph count: {paragraph_count}",
        f"- Figure-caption count: {figure_caption_count}",
        f"- Table-caption count: {table_caption_count}",
        "",
        "## Section Headings",
        *_bullet_lines(section.title for section in sections),
        "",
        "## Excluded Sections",
        *(_bullet_lines(excluded_sections) if excluded_sections else ["- None"]),
        "",
        "## Validation String Presence",
        *[
            f"- `{token}`: {'present' if token in article_text else 'absent'}"
            for token in VALIDATION_TOKENS
        ],
        "",
        "## Artifact-Relative Paths",
        *[
            f"- {name}: `{_display_path(path)}`"
            for name, path in sorted(source_artifact_paths.items())
        ],
        "",
        "## Report Copies",
        *[f"- {name}: `{_display_path(path)}`" for name, path in sorted(output_paths.items())],
        "",
        "## Warnings",
        *(
            [
                f"- {warning.code}: {warning.message}"
                for warning in warnings
            ]
            if warnings
            else ["- None"]
        ),
        "",
        "No scientific summarization, LLM calls, structure parsing, or Fpocket execution occurred.",
    ]
    return "\n".join(lines) + "\n"


def _default_grobid_client_factory(settings: AppSettings, job_manager: JobManager) -> GrobidClient:
    return GrobidClient(settings, job_manager)


def _resolve_job_relative_path(workspace: JobWorkspace, artifact: FileArtifact) -> Path:
    if artifact.path.is_absolute():
        msg = f"artifact path must be job-relative: {artifact.artifact_id}"
        raise ValueError(msg)
    candidate = (workspace.job_directory / artifact.path).resolve()
    candidate.relative_to(workspace.job_directory.resolve())
    return candidate


def _paragraph_count(text: str) -> int:
    return len([part for part in text.split("\n\n") if part.strip()])


def _abstract_present(article: StructuredArticle) -> bool:
    return any(
        section.section_type == "abstract" and section.text.strip()
        for section in article.sections
    )


def _bullet_lines(items: Iterable[object]) -> list[str]:
    return [f"- {item}" for item in items]


def _display_path(path: Path) -> str:
    if not path.is_absolute():
        return path.as_posix()
    try:
        return path.relative_to(REPOSITORY_ROOT).as_posix()
    except ValueError:
        return path.name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-pdf", type=Path, default=DEFAULT_INPUT_PDF)
    parser.add_argument("--report-directory", type=Path, default=DEFAULT_REPORT_DIR)
    args = parser.parse_args()
    result = run_stage1_gsk3b_grobid(
        input_pdf=args.input_pdf,
        report_directory=args.report_directory,
    )
    print(f"Stage 1 GROBID job: {result.job_id}")
    print(f"Summary: {result.summary_report_path.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
