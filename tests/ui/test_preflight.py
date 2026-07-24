from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from pocket_platform.config import AppSettings
from pocket_platform.ui.preflight import run_ui_preflight
from pocket_platform.validation.stage8 import Stage8PreflightCheck, Stage8PreflightReport


def test_run_ui_preflight_formats_stage8_checks(tmp_path: Path) -> None:
    calls: list[tuple[Path, Path, Path]] = []

    def fake_runner(
        pdf_path: Path,
        structure_path: Path,
        report_directory: Path,
        _settings: AppSettings,
    ) -> Stage8PreflightReport:
        calls.append((pdf_path, structure_path, report_directory))
        return Stage8PreflightReport(
            passed=False,
            checked_at=datetime.now(UTC),
            checks=[
                Stage8PreflightCheck(name="input_pdf", passed=True),
                Stage8PreflightCheck(
                    name="grobid",
                    passed=False,
                    failure_category="service_unavailable",
                    message="GROBID is unavailable",
                ),
            ],
        )

    result = run_ui_preflight(
        pdf_path=tmp_path / "paper.pdf",
        structure_path=tmp_path / "structure.pdb",
        report_directory=tmp_path / "report",
        settings=AppSettings(),
        preflight_runner=fake_runner,
    )

    assert calls == [(tmp_path / "paper.pdf", tmp_path / "structure.pdb", tmp_path / "report")]
    assert result.passed is False
    assert result.rows[0].check == "input_pdf"
    assert result.rows[0].status == "pass"
    assert result.rows[1].check == "grobid"
    assert result.rows[1].status == "fail"
    assert result.rows[1].failure_category == "service_unavailable"


def test_preflight_only_wrapper_does_not_create_scientific_outputs(tmp_path: Path) -> None:
    def fake_runner(
        _pdf_path: Path,
        _structure_path: Path,
        _report_directory: Path,
        _settings: AppSettings,
    ) -> Stage8PreflightReport:
        return Stage8PreflightReport(
            passed=True,
            checked_at=datetime.now(UTC),
            checks=[
                Stage8PreflightCheck(name="input_pdf", passed=True),
                Stage8PreflightCheck(name="input_structure", passed=True),
                Stage8PreflightCheck(name="writable_report_directory", passed=True),
                Stage8PreflightCheck(name="writable_job_root", passed=True),
                Stage8PreflightCheck(name="grobid", passed=True),
                Stage8PreflightCheck(name="ollama", passed=True),
                Stage8PreflightCheck(name="docker_cli", passed=True),
                Stage8PreflightCheck(name="fpocket_docker_image", passed=True),
                Stage8PreflightCheck(name="fpocket_docker_help", passed=True),
            ],
        )

    report_directory = tmp_path / "report"
    result = run_ui_preflight(
        pdf_path=tmp_path / "paper.pdf",
        structure_path=tmp_path / "structure.pdb",
        report_directory=report_directory,
        settings=AppSettings(),
        preflight_runner=fake_runner,
    )

    assert result.passed is True
    assert [row.check for row in result.rows] == [
        "input_pdf",
        "input_structure",
        "writable_report_directory",
        "writable_job_root",
        "grobid",
        "ollama",
        "docker_cli",
        "fpocket_docker_image",
        "fpocket_docker_help",
    ]
    assert not (report_directory / "pipeline_state.json").exists()
    assert not (report_directory / "complete_report.json").exists()
