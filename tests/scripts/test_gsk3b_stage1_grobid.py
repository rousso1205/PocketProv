from pathlib import Path

import httpx
import pytest

from pocket_platform.config import AppSettings, FileInputSettings, GrobidSettings
from pocket_platform.exceptions import GrobidConnectionError
from pocket_platform.jobs.artifacts import load_manifest
from pocket_platform.jobs.manager import JobManager
from pocket_platform.literature.grobid_client import GrobidClient
from scripts.run_gsk3b_stage1_grobid import run_stage1_gsk3b_grobid

FIXTURE = Path("tests/fixtures/grobid/gsk3b_stage1_tei.xml")
TOKENS = ("GSK3B", "DAPK1", "morin", "Lys85", "Asp133", "Val135", "Asn64", "C-4'")


def test_stage1_writes_required_outputs_without_real_grobid(tmp_path: Path) -> None:
    input_pdf = write_pdf(tmp_path)
    report_directory = tmp_path / "reports" / "stage1"
    settings = make_settings(tmp_path)

    result = run_stage1_gsk3b_grobid(
        input_pdf=input_pdf,
        report_directory=report_directory,
        settings=settings,
        grobid_client_factory=mocked_grobid_factory,
    )

    expected_files = {
        "raw_tei.xml",
        "cleaned_article.txt",
        "structured_article.json",
        "stage1_summary.md",
    }
    assert {path.name for path in report_directory.iterdir()} == expected_files
    assert result.input_pdf_artifact.path == Path("input") / "gsk3b_morin_paper.pdf"
    assert not result.input_pdf_artifact.path.is_absolute()

    cleaned = (report_directory / "cleaned_article.txt").read_text(encoding="utf-8")
    structured = (report_directory / "structured_article.json").read_text(encoding="utf-8")
    summary = (report_directory / "stage1_summary.md").read_text(encoding="utf-8")
    for token in TOKENS:
        assert token in cleaned
        assert token in structured
        assert f"`{token}`: present" in summary

    assert "Acknowledgements" not in cleaned
    assert "References" not in cleaned
    assert "Figure-caption count: 1" in summary
    assert "Table-caption count: 1" in summary
    assert "No scientific summarization, LLM calls, structure parsing, or Fpocket" in summary
    assert str(tmp_path) not in summary

    job_directory = settings.file_inputs.job_root_directory / result.job_id
    manifest_ids = {artifact.artifact_id for artifact in load_manifest(job_directory)}
    assert result.source_artifact_paths["raw_tei"] == Path("grobid") / "gsk3b_morin_paper.tei.xml"
    assert any(str(artifact_id).startswith("grobid:tei:") for artifact_id in manifest_ids)
    assert any(str(artifact_id).startswith("literature:cleaned:") for artifact_id in manifest_ids)


def test_stage1_preserves_registered_input_when_grobid_fails(tmp_path: Path) -> None:
    input_pdf = write_pdf(tmp_path)
    settings = make_settings(tmp_path)

    with pytest.raises(GrobidConnectionError):
        run_stage1_gsk3b_grobid(
            input_pdf=input_pdf,
            report_directory=tmp_path / "reports" / "stage1",
            settings=settings,
            grobid_client_factory=failing_grobid_factory,
        )

    job_directories = list(settings.file_inputs.job_root_directory.iterdir())
    assert len(job_directories) == 1
    manifest = load_manifest(job_directories[0])
    assert [artifact.artifact_type for artifact in manifest] == ["pdf"]
    assert manifest[0].path == Path("input") / "gsk3b_morin_paper.pdf"


def mocked_grobid_factory(settings: AppSettings, job_manager: JobManager) -> GrobidClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=FIXTURE.read_bytes(),
            headers={"content-type": "application/xml"},
        )

    return GrobidClient(
        settings,
        job_manager,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def failing_grobid_factory(settings: AppSettings, job_manager: JobManager) -> GrobidClient:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    return GrobidClient(
        settings,
        job_manager,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def make_settings(tmp_path: Path) -> AppSettings:
    return AppSettings(
        file_inputs=FileInputSettings(
            maximum_pdf_size_mb=1,
            maximum_structure_size_mb=1,
            job_root_directory=tmp_path / "jobs",
        ),
        grobid=GrobidSettings(
            base_url="http://grobid.test",
            connect_timeout_seconds=0.1,
            read_timeout_seconds=0.1,
            retry_count=0,
        ),
    )


def write_pdf(tmp_path: Path) -> Path:
    input_pdf = tmp_path / "input" / "gsk3b_morin_paper.pdf"
    input_pdf.parent.mkdir(parents=True)
    input_pdf.write_bytes(b"%PDF-1.7\nstage1 fixture")
    return input_pdf
