"""Client for local GROBID full-text PDF-to-TEI parsing."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol
from uuid import uuid4

import httpx
from pydantic import BaseModel

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import (
    ArtifactWriteError,
    GrobidConnectionError,
    GrobidResponseError,
    GrobidServiceUnavailableError,
    GrobidTimeoutError,
    InvalidGrobidResponseError,
)
from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
    load_manifest,
    sha256_bytes,
    unique_destination,
)
from pocket_platform.jobs.manager import JobManager
from pocket_platform.literature.article_cleaner import (
    clean_structured_article,
    cleaned_text_artifact_provenance,
    cleaned_text_bytes,
)
from pocket_platform.literature.tei_parser import parse_tei_article, parse_tei_root
from pocket_platform.schemas.common import FileArtifact, WarningRecord
from pocket_platform.schemas.literature import StructuredArticle

GROBID_FULL_TEXT_PATH = "/api/processFulltextDocument"


class HttpClient(Protocol):
    """Subset of httpx clients used by the GROBID integration."""

    def post(
        self,
        url: str,
        *,
        files: dict[str, tuple[str, bytes, str]],
        timeout: httpx.Timeout,
    ) -> httpx.Response:
        """Post multipart PDF content to GROBID."""


class GrobidParseResult(BaseModel):
    """Structured output and artifacts from one GROBID parsing request."""

    article: StructuredArticle
    raw_tei_artifact: FileArtifact
    cleaned_text_artifact: FileArtifact
    warnings: list[WarningRecord] = []


class GrobidClient:
    """Call GROBID and persist raw TEI plus cleaned structured-text artifacts."""

    def __init__(
        self,
        settings: AppSettings,
        job_manager: JobManager,
        *,
        http_client: HttpClient | None = None,
    ) -> None:
        self.settings = settings
        self.job_manager = job_manager
        self.http_client = http_client or httpx.Client()

    def process_pdf(self, job_id: str, pdf_artifact: FileArtifact) -> GrobidParseResult:
        """Parse a manifest-resolved PDF artifact into a structured article.

        No full article text is logged or exposed through exception messages.
        """

        workspace = self.job_manager.require_job(job_id)
        manifest_artifact = _resolve_manifest_artifact(workspace.job_directory, pdf_artifact)
        if manifest_artifact.artifact_type != "pdf":
            raise InvalidGrobidResponseError("GROBID input artifact must have artifact_type='pdf'")

        pdf_path = _resolve_artifact_path(workspace.job_directory, manifest_artifact)
        pdf_bytes = pdf_path.read_bytes()
        tei_bytes = self._request_full_text(manifest_artifact.path.name, pdf_bytes)
        parse_tei_root(tei_bytes)

        raw_tei_artifact = _save_generated_artifact(
            job_directory=workspace.job_directory,
            directory=workspace.directories["grobid"],
            filename=f"{Path(manifest_artifact.path.name).stem}.tei.xml",
            content=tei_bytes,
            artifact_type="tei_xml",
            provenance=f"GROBID full-text TEI from PDF artifact {manifest_artifact.artifact_id}",
            artifact_id=f"grobid:tei:{uuid4().hex}",
        )
        article = parse_tei_article(
            tei_bytes,
            paper_id=manifest_artifact.artifact_id or manifest_artifact.path.stem,
            source_artifact_id=raw_tei_artifact.artifact_id or "",
        )
        cleaned_article, warnings = clean_structured_article(article)
        cleaned_artifact = _save_generated_artifact(
            job_directory=workspace.job_directory,
            directory=workspace.directories["literature"],
            filename=f"{Path(manifest_artifact.path.name).stem}.cleaned.txt",
            content=cleaned_text_bytes(cleaned_article),
            artifact_type="cleaned_text",
            provenance=cleaned_text_artifact_provenance(raw_tei_artifact),
            artifact_id=f"literature:cleaned:{uuid4().hex}",
        )
        return GrobidParseResult(
            article=cleaned_article,
            raw_tei_artifact=raw_tei_artifact,
            cleaned_text_artifact=cleaned_artifact,
            warnings=warnings,
        )

    def _request_full_text(self, filename: str, pdf_bytes: bytes) -> bytes:
        url = _join_url(self.settings.grobid.base_url, GROBID_FULL_TEXT_PATH)
        timeout = httpx.Timeout(
            connect=self.settings.grobid.connect_timeout_seconds,
            read=self.settings.grobid.read_timeout_seconds,
            write=self.settings.grobid.read_timeout_seconds,
            pool=self.settings.grobid.connect_timeout_seconds,
        )
        attempts = self.settings.grobid.retry_count + 1
        last_error: Exception | None = None
        for _ in range(attempts):
            try:
                response = self.http_client.post(
                    url,
                    files={"input": (filename, pdf_bytes, "application/pdf")},
                    timeout=timeout,
                )
                return _validated_tei_response(response)
            except httpx.TimeoutException as error:
                last_error = error
            except httpx.ConnectError as error:
                last_error = error
            except httpx.RequestError as error:
                last_error = error

        if isinstance(last_error, httpx.TimeoutException):
            raise GrobidTimeoutError("GROBID request timed out") from last_error
        if isinstance(last_error, httpx.ConnectError):
            raise GrobidConnectionError("failed to connect to GROBID service") from last_error
        if last_error is not None:
            raise GrobidServiceUnavailableError("GROBID service request failed") from last_error
        raise GrobidServiceUnavailableError("GROBID service request was not attempted")


def _validated_tei_response(response: httpx.Response) -> bytes:
    if response.status_code < 200 or response.status_code >= 300:
        raise GrobidResponseError(f"GROBID returned HTTP status {response.status_code}")

    content_type = response.headers.get("content-type", "").lower()
    if not any(marker in content_type for marker in ("xml", "tei")):
        raise InvalidGrobidResponseError("GROBID response content type is not XML/TEI")
    content = response.content
    parse_tei_root(content)
    return content


def _resolve_manifest_artifact(job_directory: Path, artifact: FileArtifact) -> FileArtifact:
    if not artifact.artifact_id:
        raise InvalidGrobidResponseError("PDF artifact must include an artifact_id")
    for manifest_artifact in load_manifest(job_directory):
        if manifest_artifact.artifact_id == artifact.artifact_id:
            return manifest_artifact
    raise InvalidGrobidResponseError("PDF artifact_id is not present in the job manifest")


def _resolve_artifact_path(job_directory: Path, artifact: FileArtifact) -> Path:
    if artifact.path.is_absolute():
        raise InvalidGrobidResponseError("artifact manifest contains an absolute path")
    candidate = (job_directory / artifact.path).resolve()
    try:
        candidate.relative_to(job_directory.resolve())
    except ValueError as error:
        raise InvalidGrobidResponseError("artifact path escapes the job directory") from error
    return candidate


def _save_generated_artifact(
    *,
    job_directory: Path,
    directory: Path,
    filename: str,
    content: bytes,
    artifact_type: str,
    provenance: str,
    artifact_id: str,
) -> FileArtifact:
    destination = unique_destination(directory, filename)
    try:
        atomic_write_bytes(destination, content)
        artifact = create_file_artifact(
            job_directory=job_directory,
            saved_path=destination,
            artifact_type=artifact_type,
            provenance=provenance,
            artifact_id=artifact_id,
            sha256=sha256_bytes(content),
            generated_by="pocket_platform.literature.grobid_client",
        )
        add_artifact_to_manifest(job_directory, artifact)
    except ArtifactWriteError:
        raise
    return artifact


def _join_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"
