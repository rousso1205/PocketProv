from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from tests.evaluation.test_benchmark_runner import write_manifest


def test_stage9c_cli_success_exit_code(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json", "strict_pass.json"])
    command = [
        sys.executable,
        "scripts/run_stage9c_policy_benchmark.py",
        "--manifest",
        str(manifest),
        "--output-root",
        str(tmp_path / "out"),
        "--benchmark-id",
        "cli-fixture",
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert "Benchmark ID: cli-fixture" in completed.stdout
    assert "Candidate count: 2" in completed.stdout
    assert (tmp_path / "out" / "cli-fixture" / "benchmark_policy_summary.json").exists()


def test_stage9c_cli_failure_exit_code(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "scripts/run_stage9c_policy_benchmark.py",
        "--manifest",
        str(tmp_path / "missing.json"),
        "--output-root",
        str(tmp_path / "out"),
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 1
    assert "Stage 9c failed:" in completed.stdout


def test_stage9c_cli_dry_run_writes_no_files(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json"])
    command = [
        sys.executable,
        "scripts/run_stage9c_policy_benchmark.py",
        "--manifest",
        str(manifest),
        "--output-root",
        str(tmp_path / "out"),
        "--dry-run",
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert "Dry run: yes" in completed.stdout
    assert not (tmp_path / "out").exists()


def test_stage9c_cli_windows_style_paths(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json"])
    output_root = Path(str(tmp_path / "windows-out"))
    command = [
        sys.executable,
        "scripts/run_stage9c_policy_benchmark.py",
        "--manifest",
        str(manifest),
        "--output-root",
        str(output_root),
        "--overwrite",
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert output_root.exists()
