from __future__ import annotations

import subprocess
import sys
from pathlib import Path

FIXTURE_MANIFEST = Path("tests/fixtures/evaluation/stage9d/manifest.json")


def test_stage9d_cli_success_exit_code(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "scripts/run_stage9d_pilot_benchmark.py",
        "--manifest",
        str(FIXTURE_MANIFEST),
        "--output-root",
        str(tmp_path / "out"),
        "--benchmark-id",
        "cli-pilot",
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert "Benchmark ID: cli-pilot" in completed.stdout
    assert "Target count: 2" in completed.stdout
    assert (tmp_path / "out" / "cli-pilot" / "pilot_benchmark_summary.json").exists()


def test_stage9d_cli_failure_exit_code(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "scripts/run_stage9d_pilot_benchmark.py",
        "--manifest",
        str(tmp_path / "missing.json"),
        "--output-root",
        str(tmp_path / "out"),
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 1
    assert "Stage 9d failed:" in completed.stdout


def test_stage9d_cli_dry_run_writes_no_files(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "scripts/run_stage9d_pilot_benchmark.py",
        "--manifest",
        str(FIXTURE_MANIFEST),
        "--output-root",
        str(tmp_path / "out"),
        "--dry-run",
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert "Dry run: yes" in completed.stdout
    assert not (tmp_path / "out").exists()


def test_stage9d_cli_windows_style_paths(tmp_path: Path) -> None:
    output_root = Path(str(tmp_path / "windows-out"))
    command = [
        sys.executable,
        "scripts/run_stage9d_pilot_benchmark.py",
        "--manifest",
        str(FIXTURE_MANIFEST),
        "--output-root",
        str(output_root),
        "--overwrite",
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert output_root.exists()
