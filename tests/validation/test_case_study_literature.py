from __future__ import annotations

import json
from pathlib import Path

import pytest

from pocket_platform.config import AppSettings, FileInputSettings
from pocket_platform.jobs.artifacts import atomic_write_bytes, create_file_artifact, sha256_bytes
from pocket_platform.jobs.manager import JobManager
from pocket_platform.literature.article_cleaner import clean_structured_article, cleaned_text_bytes
from pocket_platform.literature.grobid_client import GrobidParseResult
from pocket_platform.literature.tei_parser import parse_tei_article
from pocket_platform.schemas.common import FileArtifact
from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_literature import (
    CaseStudyLiteratureIngestionError,
    run_case_study_literature_ingestion,
)


class FixtureGrobidClient:
    def __init__(
        self,
        job_manager: JobManager,
        *,
        failing_filenames: set[str] | None = None,
    ) -> None:
        self.job_manager = job_manager
        self.failing_filenames = failing_filenames or set()

    def process_pdf(self, job_id: str, pdf_artifact: FileArtifact) -> GrobidParseResult:
        filename = pdf_artifact.path.name
        if filename in self.failing_filenames:
            raise ValueError("fixture_grobid_failure")

        workspace = self.job_manager.require_job(job_id)
        tei_bytes = _tei_bytes(filename)
        raw_path = workspace.directories["grobid"] / f"{Path(filename).stem}.tei.xml"
        atomic_write_bytes(raw_path, tei_bytes)
        raw_artifact = create_file_artifact(
            job_directory=workspace.job_directory,
            saved_path=raw_path,
            artifact_type="tei_xml",
            provenance=f"fixture TEI from {pdf_artifact.artifact_id}",
            artifact_id=f"fixture:tei:{Path(filename).stem}",
            sha256=sha256_bytes(tei_bytes),
            generated_by="tests",
        )

        article = parse_tei_article(
            tei_bytes,
            paper_id=pdf_artifact.artifact_id or Path(filename).stem,
            source_artifact_id=raw_artifact.artifact_id or "",
        )
        cleaned_article, warnings = clean_structured_article(article)
        cleaned_bytes = cleaned_text_bytes(cleaned_article)
        cleaned_path = workspace.directories["literature"] / f"{Path(filename).stem}.cleaned.txt"
        atomic_write_bytes(cleaned_path, cleaned_bytes)
        cleaned_artifact = create_file_artifact(
            job_directory=workspace.job_directory,
            saved_path=cleaned_path,
            artifact_type="cleaned_text",
            provenance=f"fixture cleaned text from {raw_artifact.artifact_id}",
            artifact_id=f"fixture:cleaned:{Path(filename).stem}",
            sha256=sha256_bytes(cleaned_bytes),
            generated_by="tests",
        )
        return GrobidParseResult(
            article=cleaned_article,
            raw_tei_artifact=raw_artifact,
            cleaned_text_artifact=cleaned_artifact,
            warnings=warnings,
        )


def test_ingests_two_configured_pdfs_independently(tmp_path: Path) -> None:
    config_path = _write_case_config(
        tmp_path,
        ["input/first.pdf", "input/second.pdf"],
    )
    _write_pdf(tmp_path / "case" / "input" / "first.pdf")
    _write_pdf(tmp_path / "case" / "input" / "second.pdf")
    settings, job_manager = _settings_and_job_manager(tmp_path)

    result = run_case_study_literature_ingestion(
        config_path=config_path,
        settings=settings,
        grobid_client=FixtureGrobidClient(job_manager),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert [article.article_id for article in result.articles] == [
        "gsk3b-8vme-article-0001",
        "gsk3b-8vme-article-0002",
    ]
    assert result.summary.pdfs_configured == 2
    assert result.summary.pdfs_found == 2
    assert result.summary.pdfs_successfully_parsed == 2
    assert result.summary.pdfs_failed == 0
    assert result.summary.grobid_success_rate == 1.0
    assert result.articles[0].title == "GSK3B 8VME literature fixture first.pdf"
    assert result.articles[0].abstract_available is True
    assert result.articles[0].figure_caption_count == 1
    assert result.articles[0].table_caption_count == 1
    assert (tmp_path / "case" / result.articles[0].raw_tei_path).exists()
    assert (tmp_path / "case" / result.articles[0].cleaned_text_path).exists()


def test_records_failed_pdf_without_losing_successful_article(tmp_path: Path) -> None:
    config_path = _write_case_config(
        tmp_path,
        ["input/first.pdf", "input/failing.pdf"],
    )
    _write_pdf(tmp_path / "case" / "input" / "first.pdf")
    _write_pdf(tmp_path / "case" / "input" / "failing.pdf")
    settings, job_manager = _settings_and_job_manager(tmp_path)

    result = run_case_study_literature_ingestion(
        config_path=config_path,
        settings=settings,
        grobid_client=FixtureGrobidClient(job_manager, failing_filenames={"failing.pdf"}),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.pdfs_found == 2
    assert result.summary.pdfs_successfully_parsed == 1
    assert result.summary.pdfs_failed == 1
    assert result.summary.grobid_success_rate == 0.5
    assert result.summary.warnings == ["one_or_more_configured_pdfs_failed"]
    assert result.articles[1].parse_status == "failed"
    assert result.articles[1].grobid_status == "failed"
    assert result.articles[1].cleaned_text_status == "not_started"
    assert result.articles[1].errors == ["ValueError"]


def test_missing_pdf_reports_not_started_grobid(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, ["input/missing.pdf"])
    settings, job_manager = _settings_and_job_manager(tmp_path)

    result = run_case_study_literature_ingestion(
        config_path=config_path,
        settings=settings,
        grobid_client=FixtureGrobidClient(job_manager),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.pdfs_found == 0
    assert result.summary.pdfs_successfully_parsed == 0
    assert result.summary.pdfs_failed == 1
    assert result.articles[0].grobid_status == "not_started"
    assert result.articles[0].errors == ["configured PDF is missing"]


def test_duplicate_pdf_basenames_do_not_overwrite_outputs(tmp_path: Path) -> None:
    config_path = _write_case_config(
        tmp_path,
        ["input/a/paper.pdf", "input/b/paper.pdf"],
    )
    _write_pdf(tmp_path / "case" / "input" / "a" / "paper.pdf")
    _write_pdf(tmp_path / "case" / "input" / "b" / "paper.pdf")
    settings, job_manager = _settings_and_job_manager(tmp_path)

    result = run_case_study_literature_ingestion(
        config_path=config_path,
        settings=settings,
        grobid_client=FixtureGrobidClient(job_manager),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    raw_paths = [article.raw_tei_path for article in result.articles]
    cleaned_paths = [article.cleaned_text_path for article in result.articles]
    assert raw_paths == [
        "literature/raw_tei/gsk3b-8vme-article-0001.tei.xml",
        "literature/raw_tei/gsk3b-8vme-article-0002.tei.xml",
    ]
    assert cleaned_paths == [
        "literature/cleaned/gsk3b-8vme-article-0001.cleaned.txt",
        "literature/cleaned/gsk3b-8vme-article-0002.cleaned.txt",
    ]
    assert raw_paths[0] != raw_paths[1]


def test_persisted_json_uses_relative_paths_only(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, ["input/first.pdf"])
    _write_pdf(tmp_path / "case" / "input" / "first.pdf")
    settings, job_manager = _settings_and_job_manager(tmp_path)

    run_case_study_literature_ingestion(
        config_path=config_path,
        settings=settings,
        grobid_client=FixtureGrobidClient(job_manager),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    articles_text = (tmp_path / "case" / "literature" / "literature_articles.json").read_text(
        encoding="utf-8"
    )
    summary_text = (
        tmp_path / "case" / "literature" / "literature_processing_summary.json"
    ).read_text(encoding="utf-8")
    assert str(tmp_path).replace("\\", "/") not in articles_text.replace("\\", "/")
    assert str(tmp_path).replace("\\", "/") not in summary_text.replace("\\", "/")
    assert "literature/raw_tei/gsk3b-8vme-article-0001.tei.xml" in articles_text


def test_refuses_to_overwrite_existing_literature_output(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, ["input/first.pdf"])
    _write_pdf(tmp_path / "case" / "input" / "first.pdf")
    (tmp_path / "case" / "literature").mkdir()
    settings, job_manager = _settings_and_job_manager(tmp_path)

    with pytest.raises(CaseStudyLiteratureIngestionError, match="already exists"):
        run_case_study_literature_ingestion(
            config_path=config_path,
            settings=settings,
            grobid_client=FixtureGrobidClient(job_manager),
        )


def test_output_is_isolated_from_frozen_alzheimers_benchmark(tmp_path: Path) -> None:
    frozen_summary = Path(
        "data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_summary.md"
    )
    before = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    config_path = _write_case_config(tmp_path, ["input/first.pdf"])
    _write_pdf(tmp_path / "case" / "input" / "first.pdf")
    settings, job_manager = _settings_and_job_manager(tmp_path)

    run_case_study_literature_ingestion(
        config_path=config_path,
        settings=settings,
        grobid_client=FixtureGrobidClient(job_manager),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    after = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    assert after == before


def test_summary_json_matches_article_records(tmp_path: Path) -> None:
    config_path = _write_case_config(
        tmp_path,
        ["input/first.pdf", "input/second.pdf"],
    )
    _write_pdf(tmp_path / "case" / "input" / "first.pdf")
    _write_pdf(tmp_path / "case" / "input" / "second.pdf")
    settings, job_manager = _settings_and_job_manager(tmp_path)

    run_case_study_literature_ingestion(
        config_path=config_path,
        settings=settings,
        grobid_client=FixtureGrobidClient(job_manager),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    summary = json.loads(
        (tmp_path / "case" / "literature" / "literature_processing_summary.json").read_text(
            encoding="utf-8"
        )
    )
    assert summary["article_ids"] == [
        "gsk3b-8vme-article-0001",
        "gsk3b-8vme-article-0002",
    ]
    assert summary["total_parsed_sections"] == 10
    assert summary["mean_sections_per_successfully_parsed_article"] == 5.0
    assert summary["total_figure_captions"] == 2
    assert summary["total_table_captions"] == 2


def _settings_and_job_manager(tmp_path: Path) -> tuple[AppSettings, JobManager]:
    settings = AppSettings(
        file_inputs=FileInputSettings(job_root_directory=tmp_path / "runs")
    )
    return settings, JobManager(settings)


def _write_case_config(tmp_path: Path, literature_paths: list[str]) -> Path:
    case_root = tmp_path / "case"
    (case_root / "input").mkdir(parents=True)
    config = gsk3b_8vme_case_study_config().model_copy(
        update={
            "case_study_root": "case",
            "literature_pdf_paths": literature_paths,
            "literature_files": literature_paths,
        }
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    return config_path


def _write_pdf(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.7\nfixture\n%%EOF\n")


def _tei_bytes(filename: str) -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader>
    <fileDesc>
      <titleStmt>
        <title>GSK3B 8VME literature fixture {filename}</title>
      </titleStmt>
      <publicationStmt>
        <date>2026</date>
      </publicationStmt>
      <sourceDesc>
        <biblStruct>
          <analytic>
            <author><persName>Fixture Author</persName></author>
          </analytic>
          <idno type="DOI">10.0000/fixture</idno>
        </biblStruct>
      </sourceDesc>
    </fileDesc>
    <profileDesc>
      <abstract>
        <p>GSK3B residue evidence is preserved exactly in this fixture.</p>
      </abstract>
    </profileDesc>
  </teiHeader>
  <text>
    <body>
      <div>
        <head>Introduction</head>
        <p>The article discusses GSK3B and the 8VME publication case study.</p>
      </div>
      <div>
        <head>Results</head>
        <p>Lys85 and Asp133 are mentioned as residue-level text.</p>
      </div>
      <figure>
        <label>Figure 1</label>
        <figDesc>Binding-site figure caption mentioning Val135.</figDesc>
      </figure>
      <table>
        <label>Table 1</label>
        <p>Residue table caption mentioning Asn64.</p>
      </table>
      <div>
        <head>Acknowledgements</head>
        <p>This administrative section is excluded during cleaning.</p>
      </div>
    </body>
  </text>
</TEI>
""".encode()
