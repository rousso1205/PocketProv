"""Streamlit preflight helpers built on the Stage 8 preflight contract."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel

from pocket_platform.config import AppSettings
from pocket_platform.validation.stage8 import (
    Stage8PreflightReport,
    run_stage8_preflight,
)

PreflightRunner = Callable[[Path, Path, Path, AppSettings], Stage8PreflightReport]


class UiPreflightRow(BaseModel):
    """One user-facing preflight row for the Streamlit table."""

    check: str
    status: str
    failure_category: str | None = None
    message: str | None = None


class UiPreflightResult(BaseModel):
    """Display-ready preflight result.

    This object is intentionally separate from scientific pipeline outputs.
    Running it must not create an analysis job, call the LLM for extraction, or
    run Fpocket analysis.
    """

    passed: bool
    rows: list[UiPreflightRow]


def run_ui_preflight(
    *,
    pdf_path: Path,
    structure_path: Path,
    report_directory: Path,
    settings: AppSettings | None = None,
    preflight_runner: PreflightRunner = run_stage8_preflight,
) -> UiPreflightResult:
    """Run service/input preflight checks without creating a scientific job."""

    report = preflight_runner(
        pdf_path,
        structure_path,
        report_directory,
        settings or AppSettings(),
    )
    return UiPreflightResult(
        passed=report.passed,
        rows=[
            UiPreflightRow(
                check=check.name,
                status="pass" if check.passed else "fail",
                failure_category=check.failure_category,
                message=check.message,
            )
            for check in report.checks
        ],
    )
