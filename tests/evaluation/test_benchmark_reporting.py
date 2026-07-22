from __future__ import annotations

from pathlib import Path

from pocket_platform.evaluation.benchmark_runner import run_policy_benchmark
from tests.evaluation.test_benchmark_runner import write_manifest


def test_markdown_contains_required_scientific_safety_statements(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json"])
    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")
    assert result.output_directory is not None

    report = (result.output_directory / "benchmark_policy_summary.md").read_text(
        encoding="utf-8"
    )

    assert "Ranking scores are not probabilities" in report
    assert "No ligand coordinates were used" in report
    assert "No production Stage 1-8 behavior was modified" in report
    assert "does not claim MMEF is better" in report
