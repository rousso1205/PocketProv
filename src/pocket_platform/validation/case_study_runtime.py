"""Publication-only runtime recording for isolated case studies."""

from __future__ import annotations

import json
import os
import platform
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class StageRuntimeRecord(BaseModel):
    """Runtime for one publication case-study stage."""

    stage_name: str
    status: str
    duration_seconds: float = Field(ge=0.0)
    warning: str | None = None


class CaseStudyRuntimeSummary(BaseModel):
    """Publication runtime and platform summary."""

    target_id: str
    generated_at: str
    total_runtime_seconds: float = Field(ge=0.0)
    stage_runtimes: list[StageRuntimeRecord] = Field(default_factory=list)
    input_pdf_count: int = Field(ge=0)
    generated_artifact_count: int = Field(ge=0)
    platform: dict[str, str]
    peak_memory_unavailable_reason: str = "not_recorded_without_invasive_instrumentation"


class RuntimeRecorder:
    """Small deterministic helper for measuring publication-stage runtimes."""

    def __init__(self, *, target_id: str, case_root: Path, input_pdf_count: int) -> None:
        self.target_id = target_id
        self.case_root = case_root
        self.input_pdf_count = input_pdf_count
        self._start = perf_counter()
        self.records: list[StageRuntimeRecord] = []

    def run(self, stage_name: str, func: Callable[[], T]) -> T:
        """Run one stage, recording duration and re-raising failures."""

        start = perf_counter()
        try:
            result = func()
        except Exception as error:
            self.records.append(
                StageRuntimeRecord(
                    stage_name=stage_name,
                    status="failed",
                    duration_seconds=round(perf_counter() - start, 6),
                    warning=str(error),
                )
            )
            raise
        self.records.append(
            StageRuntimeRecord(
                stage_name=stage_name,
                status="succeeded",
                duration_seconds=round(perf_counter() - start, 6),
            )
        )
        return result

    def summary(self, *, generated_at: str | None = None) -> CaseStudyRuntimeSummary:
        """Build a runtime summary for persisted publication outputs."""

        return CaseStudyRuntimeSummary(
            target_id=self.target_id,
            generated_at=generated_at or datetime.now(UTC).replace(microsecond=0).isoformat(),
            total_runtime_seconds=round(perf_counter() - self._start, 6),
            stage_runtimes=self.records,
            input_pdf_count=self.input_pdf_count,
            generated_artifact_count=_artifact_count(self.case_root),
            platform={
                "python": platform.python_version(),
                "system": platform.system(),
                "release": platform.release(),
                "machine": platform.machine(),
            },
        )


def write_runtime_summary(case_root: Path, summary: CaseStudyRuntimeSummary) -> Path:
    """Persist runtime_summary.json using relative, deterministic output."""

    path = case_root / "runtime_summary.json"
    text = json.dumps(summary.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
    if _looks_absolute(text):
        raise RuntimeError("refusing to write absolute paths")
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
    return path


def _artifact_count(root: Path) -> int:
    return sum(1 for path in root.rglob("*") if path.is_file())


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
