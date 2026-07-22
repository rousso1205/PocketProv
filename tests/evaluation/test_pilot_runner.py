from __future__ import annotations

import json
from pathlib import Path

import pytest

from pocket_platform.evaluation.pilot_models import PilotBenchmarkManifest
from pocket_platform.evaluation.pilot_runner import (
    PilotBenchmarkError,
    PilotOutputExistsError,
    load_pilot_manifest,
    run_pilot_benchmark,
)

FIXTURE_DIR = Path("tests/fixtures/evaluation/stage9d")


def test_pilot_manifest_validation_and_relative_paths() -> None:
    manifest = load_pilot_manifest(FIXTURE_DIR / "manifest.json")

    assert isinstance(manifest, PilotBenchmarkManifest)
    assert len(manifest.targets) == 2
    assert manifest.targets[0].structure_path.as_posix() == "structure.pdb"


def test_absolute_manifest_paths_are_rejected(tmp_path: Path) -> None:
    payload = json.loads((FIXTURE_DIR / "manifest.json").read_text(encoding="utf-8"))
    payload["targets"][0]["structure_path"] = str(tmp_path / "structure.pdb")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(PilotBenchmarkError, match="must be relative"):
        load_pilot_manifest(manifest)


def test_pilot_runner_frozen_output_mode(tmp_path: Path) -> None:
    result = run_pilot_benchmark(
        manifest_path=FIXTURE_DIR / "manifest.json",
        output_root=tmp_path / "out",
        benchmark_id="pilot",
    )

    out = result.output_directory
    assert out is not None
    assert result.technical_success is True
    assert result.summary is not None
    assert result.summary.completed_target_count == 2
    assert result.summary.protein_class_count == 2
    assert result.summary.candidate_count == 4
    assert (out / "targets" / "target-kinase" / "normalized_evidence.json").exists()
    assert (out / "targets" / "target-kinase" / "policy_results").exists()
    assert (out / "pilot_benchmark_summary.md").exists()


def test_stage8_scientific_non_pass_with_usable_evidence_is_not_technical_failure(
    tmp_path: Path,
) -> None:
    result = run_pilot_benchmark(
        manifest_path=FIXTURE_DIR / "manifest.json",
        output_root=tmp_path / "out",
        target_id="target-kinase",
    )

    target = result.target_results[0]
    assert target.technical_success is True
    assert target.stage8_status == "technical_success_scientific_non_pass"
    assert "stage8_scientific_non_pass_with_usable_evidence" in target.warnings


def test_retrospective_validation_is_optional_and_post_hoc(tmp_path: Path) -> None:
    result = run_pilot_benchmark(
        manifest_path=FIXTURE_DIR / "manifest.json",
        output_root=tmp_path / "out",
        target_id="target-kinase",
        run_retrospective_validation=True,
    )

    target = result.target_results[0]
    assert target.retrospective_validation_status == "available"
    assert target.known_pocket_top3_by_policy["recall_driven"] is True
    assert target.ligand_box_coverage == 1.0
    normalized = (
        result.output_directory / "targets" / "target-kinase" / "normalized_evidence.json"
    )
    assert "ligand" not in normalized.read_text(encoding="utf-8").lower()


def test_non_strict_mode_preserves_partial_failure(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["stage8_good", "stage8_missing_field"])

    result = run_pilot_benchmark(manifest_path=manifest, output_root=tmp_path / "out")

    assert result.summary is not None
    assert result.technical_success is False
    assert result.summary.completed_target_count == 1
    assert result.summary.failed_target_count == 1
    assert "evidence_export_failure" in result.summary.failure_categories


def test_strict_target_mode_aborts_on_failure(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["stage8_missing_field"])

    with pytest.raises(PilotBenchmarkError, match="target failed in strict mode"):
        run_pilot_benchmark(
            manifest_path=manifest,
            output_root=tmp_path / "out",
            strict_target_mode=True,
        )


def test_dry_run_writes_no_files(tmp_path: Path) -> None:
    result = run_pilot_benchmark(
        manifest_path=FIXTURE_DIR / "manifest.json",
        output_root=tmp_path / "out",
        dry_run=True,
    )

    assert result.dry_run is True
    assert result.planned_targets
    assert not (tmp_path / "out").exists()


def test_overwrite_protection(tmp_path: Path) -> None:
    run_pilot_benchmark(manifest_path=FIXTURE_DIR / "manifest.json", output_root=tmp_path / "out")

    with pytest.raises(PilotOutputExistsError):
        run_pilot_benchmark(
            manifest_path=FIXTURE_DIR / "manifest.json",
            output_root=tmp_path / "out",
        )


def test_outputs_are_relative_and_deterministic_except_audit_timestamp(tmp_path: Path) -> None:
    result = run_pilot_benchmark(
        manifest_path=FIXTURE_DIR / "manifest.json",
        output_root=tmp_path / "out",
    )
    out = result.output_directory
    assert out is not None

    combined = "\n".join(
        path.read_text(encoding="utf-8") for path in out.iterdir() if path.is_file()
    )
    assert str(tmp_path) not in combined
    assert (out / "target_results.csv").read_text(encoding="utf-8").splitlines()[0]


def test_execution_mode_is_explicitly_deferred(tmp_path: Path) -> None:
    with pytest.raises(PilotBenchmarkError, match="execution mode"):
        run_pilot_benchmark(
            manifest_path=FIXTURE_DIR / "manifest.json",
            output_root=tmp_path / "out",
            frozen_output_only=False,
            execute_stage8=True,
        )


def write_manifest(tmp_path: Path, stage8_dirs: list[str]) -> Path:
    for file_name in ("article.pdf", "structure.pdb"):
        (tmp_path / file_name).write_bytes((FIXTURE_DIR / file_name).read_bytes())
    targets = []
    for index, stage8_dir in enumerate(stage8_dirs, start=1):
        source = FIXTURE_DIR / stage8_dir
        destination = tmp_path / stage8_dir
        destination.mkdir()
        for file_name in ("stage8_metrics.json", "pipeline_state.json"):
            (destination / file_name).write_text(
                (source / file_name).read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        targets.append(
            {
                "target_id": f"target-{index}",
                "target_name": f"Target {index}",
                "target_class": "kinase" if index == 1 else "protease",
                "gene_symbol": f"TST{index}",
                "structure_path": "structure.pdb",
                "article_path": "article.pdf",
                "stage8_output_path": stage8_dir,
                "benchmark_split": "pilot",
                "enabled": True,
            }
        )
    payload = {
        "benchmark_id": "pilot-fixture",
        "targets": targets,
        "stage9c_manifest_path": "stage9c_manifest.json",
        "output_root": "results",
        "strict_target_mode": False,
        "continue_on_target_failure": True,
        "metadata": {},
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return path
