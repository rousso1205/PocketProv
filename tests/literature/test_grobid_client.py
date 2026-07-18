from pathlib import Path

import httpx
import pytest

from pocket_platform.config import AppSettings, FileInputSettings, GrobidSettings
from pocket_platform.exceptions import (
    GrobidConnectionError,
    GrobidResponseError,
    GrobidTimeoutError,
    InvalidGrobidResponseError,
    MalformedTeiXmlError,
    NonTeiXmlError,
)
from pocket_platform.jobs.manager import JobManager
from pocket_platform.literature.grobid_client import GrobidClient
from pocket_platform.schemas.common import FileArtifact

FIXTURE = Path("tests/fixtures/grobid/sample_tei.xml")


def make_settings(tmp_path: Path, *, retry_count: int = 0) -> AppSettings:
    return AppSettings(
        file_inputs=FileInputSettings(
            maximum_pdf_size_mb=1,
            maximum_structure_size_mb=1,
            job_root_directory=tmp_path / "data" / "jobs",
        ),
        grobid=GrobidSettings(
            base_url="http://grobid.test",
            connect_timeout_seconds=0.1,
            read_timeout_seconds=0.1,
            retry_count=retry_count,
        ),
    )


def make_pdf_artifact(tmp_path: Path) -> tuple[JobManager, str, FileArtifact]:
    settings = make_settings(tmp_path)
    manager = JobManager(settings)
    workspace = manager.create_job("job-1")
    artifact = manager.save_input_file("job-1", "paper.pdf", b"%PDF-1.7\nbody")
    assert (workspace.job_directory / artifact.path).exists()
    return manager, "job-1", artifact


def test_successful_mocked_grobid_response_creates_artifacts(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    manager = JobManager(settings)
    manager.create_job("job-1")
    pdf_artifact = manager.save_input_file("job-1", "paper.pdf", b"%PDF-1.7\nbody")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://grobid.test/api/processFulltextDocument"
        return httpx.Response(
            200,
            content=FIXTURE.read_bytes(),
            headers={"content-type": "application/xml"},
        )

    client = GrobidClient(
        settings,
        manager,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    result = client.process_pdf("job-1", pdf_artifact)
    manifest = manager.load_artifact_manifest("job-1")
    manifest_ids = {artifact.artifact_id for artifact in manifest}

    assert result.article.metadata.title == "Kinase pocket observations"
    assert result.raw_tei_artifact.path == Path("grobid") / "paper.tei.xml"
    assert result.cleaned_text_artifact.path == Path("literature") / "paper.cleaned.txt"
    assert not result.raw_tei_artifact.path.is_absolute()
    assert result.raw_tei_artifact.artifact_id in manifest_ids
    assert result.cleaned_text_artifact.artifact_id in manifest_ids


def test_timeout_raises_typed_error(tmp_path: Path) -> None:
    manager, job_id, pdf_artifact = make_pdf_artifact(tmp_path)
    settings = manager.settings

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    client = GrobidClient(
        settings,
        manager,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(GrobidTimeoutError):
        client.process_pdf(job_id, pdf_artifact)


def test_connection_failure_raises_typed_error(tmp_path: Path) -> None:
    manager, job_id, pdf_artifact = make_pdf_artifact(tmp_path)
    settings = manager.settings

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection failed", request=request)

    client = GrobidClient(
        settings,
        manager,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(GrobidConnectionError):
        client.process_pdf(job_id, pdf_artifact)


def test_non_200_response_raises_typed_error(tmp_path: Path) -> None:
    manager, job_id, pdf_artifact = make_pdf_artifact(tmp_path)
    settings = manager.settings
    transport = httpx.MockTransport(lambda request: httpx.Response(503, content=b"down"))
    client = GrobidClient(settings, manager, http_client=httpx.Client(transport=transport))

    with pytest.raises(GrobidResponseError):
        client.process_pdf(job_id, pdf_artifact)


def test_invalid_content_type_raises_typed_error(tmp_path: Path) -> None:
    manager, job_id, pdf_artifact = make_pdf_artifact(tmp_path)
    settings = manager.settings
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            content=FIXTURE.read_bytes(),
            headers={"content-type": "text/plain"},
        )
    )
    client = GrobidClient(settings, manager, http_client=httpx.Client(transport=transport))

    with pytest.raises(InvalidGrobidResponseError):
        client.process_pdf(job_id, pdf_artifact)


def test_malformed_xml_response_raises_typed_error(tmp_path: Path) -> None:
    manager, job_id, pdf_artifact = make_pdf_artifact(tmp_path)
    settings = manager.settings
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            content=b"<TEI>",
            headers={"content-type": "application/xml"},
        )
    )
    client = GrobidClient(settings, manager, http_client=httpx.Client(transport=transport))

    with pytest.raises(MalformedTeiXmlError):
        client.process_pdf(job_id, pdf_artifact)


def test_non_tei_xml_response_raises_typed_error(tmp_path: Path) -> None:
    manager, job_id, pdf_artifact = make_pdf_artifact(tmp_path)
    settings = manager.settings
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            content=b"<article />",
            headers={"content-type": "application/xml"},
        )
    )
    client = GrobidClient(settings, manager, http_client=httpx.Client(transport=transport))

    with pytest.raises(NonTeiXmlError):
        client.process_pdf(job_id, pdf_artifact)


def test_manifest_resolution_requires_pdf_artifact_id(tmp_path: Path) -> None:
    manager, job_id, _ = make_pdf_artifact(tmp_path)
    settings = manager.settings
    client = GrobidClient(
        settings,
        manager,
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(500))
        ),
    )

    with pytest.raises(InvalidGrobidResponseError):
        client.process_pdf(
            job_id,
            FileArtifact(path=Path("input/paper.pdf"), artifact_type="pdf", provenance="test"),
        )
