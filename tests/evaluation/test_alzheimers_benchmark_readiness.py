from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pocket_platform.evaluation.alzheimers_benchmark_models import (
    ALZHEIMERS8_TARGET_IDS,
    ALZHEIMERS_STAGE17_MILESTONE,
    AlzheimerBenchmarkReadinessReport,
    BenchmarkStatus,
    InputStatus,
    Stage8Status,
)
from pocket_platform.evaluation.alzheimers_benchmark_readiness import (
    AlzheimerBenchmarkReadinessError,
    evaluate_alzheimers_benchmark_readiness,
    load_alzheimers_manifest,
    load_target_metadata,
    write_alzheimers_readiness_outputs,
)


def test_manifest_loading_and_all_eight_target_ids(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)

    manifest = load_alzheimers_manifest(root / "manifest.json")

    assert manifest.milestone == ALZHEIMERS_STAGE17_MILESTONE
    assert manifest.target_count == 8
    assert tuple(manifest.target_ids) == tuple(sorted(ALZHEIMERS8_TARGET_IDS))
    assert manifest.policy_set == ["baseline_hard_threshold", "recall_driven", "mmef"]


def test_valid_target_metadata_and_optional_fields(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)

    metadata = load_target_metadata(root / "targets" / "bace1" / "metadata" / "target.json")

    assert metadata.target_id == "bace1"
    assert metadata.gene_symbol == "BACE1"
    assert metadata.notes == "fixture placeholder"
    assert metadata.source_provenance[0].verification_status == "placeholder"
    assert metadata.structure_status == InputStatus.MISSING
    assert metadata.stage8_status == Stage8Status.NOT_STARTED
    assert metadata.benchmark_status == BenchmarkStatus.PLACEHOLDER


def test_missing_metadata_detection(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    (root / "targets" / "bace1" / "metadata" / "target.json").unlink()

    with pytest.raises(AlzheimerBenchmarkReadinessError, match="could not read target metadata"):
        evaluate_alzheimers_benchmark_readiness(benchmark_root=root)


def test_placeholder_only_detection(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)

    report = evaluate_alzheimers_benchmark_readiness(
        benchmark_root=root,
        generated_at="2026-07-28T00:00:00Z",
    )
    target = _target(report, "bace1")

    assert target.placeholder_only is True
    assert target.ready_for_stage8 is False
    assert target.ready_for_stage9 is False
    assert target.ready_for_publication is False


def test_structure_and_literature_file_availability(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    make_ready_inputs(root, "bace1")

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)
    target = _target(report, "bace1")

    assert target.structure_available is True
    assert target.literature_available is True
    assert target.frozen_stage8_output_available is False


def test_ready_for_stage8_false_when_metadata_are_placeholders(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    make_ready_inputs(root, "bace1")

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)

    assert _target(report, "bace1").ready_for_stage8 is False


def test_ready_for_stage8_false_when_structure_is_missing(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    update_target(
        root,
        "bace1",
        target_name="Beta secretase fixture",
        protein_class="enzyme",
        benchmark_status="incomplete",
    )
    write_pdf(root, "bace1")

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)

    assert _target(report, "bace1").ready_for_stage8 is False
    assert "structure_file" in _target(report, "bace1").missing_requirements


def test_ready_for_stage8_false_when_literature_is_missing(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    update_target(
        root,
        "bace1",
        target_name="Beta secretase fixture",
        protein_class="enzyme",
        benchmark_status="incomplete",
    )
    write_structure(root, "bace1")

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)

    assert _target(report, "bace1").ready_for_stage8 is False
    assert "literature_pdf" in _target(report, "bace1").missing_requirements


def test_ready_for_stage8_true_when_minimum_metadata_and_real_files_exist(
    tmp_path: Path,
) -> None:
    root = write_benchmark(tmp_path)
    update_target(
        root,
        "bace1",
        target_name="Beta secretase fixture",
        protein_class="enzyme",
        benchmark_status="incomplete",
    )
    make_ready_inputs(root, "bace1")
    write_stage8(root, "bace1")

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)
    target = _target(report, "bace1")

    assert target.ready_for_stage8 is True
    assert target.placeholder_only is False


def test_ready_for_stage9_false_when_only_stage8_directory_exists(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    update_target(
        root,
        "bace1",
        target_name="Beta secretase fixture",
        protein_class="enzyme",
        benchmark_status="ready_for_stage8",
    )
    make_ready_inputs(root, "bace1")

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)

    assert _target(report, "bace1").ready_for_stage9 is False
    assert "frozen_stage8_outputs" in _target(report, "bace1").missing_requirements


def test_ready_for_stage9_false_when_stage8_output_is_not_frozen(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    update_target(
        root,
        "bace1",
        target_name="Beta secretase fixture",
        protein_class="enzyme",
        benchmark_status="ready_for_stage8",
    )
    make_ready_inputs(root, "bace1")
    (root / "targets" / "bace1" / "stage8" / "stage8_metrics.json").write_text(
        "{}",
        encoding="utf-8",
    )

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)

    assert _target(report, "bace1").ready_for_stage9 is False


def test_ready_for_stage9_true_when_required_frozen_stage8_artifacts_exist(
    tmp_path: Path,
) -> None:
    root = write_benchmark(tmp_path)
    update_target(
        root,
        "bace1",
        target_name="Beta secretase fixture",
        protein_class="enzyme",
        stage8_status="frozen",
        benchmark_status="ready_for_stage9",
    )
    make_ready_inputs(root, "bace1")
    write_stage8(root, "bace1")

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)

    assert _target(report, "bace1").ready_for_stage9 is True


def test_ready_for_publication_false_for_placeholder_only_targets(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)

    assert all(not item.ready_for_publication for item in report.per_target_readiness)


def test_readiness_json_and_markdown_generation_and_required_paths(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    report = evaluate_alzheimers_benchmark_readiness(
        benchmark_root=root,
        generated_at="2026-07-28T00:00:00Z",
    )

    write_alzheimers_readiness_outputs(report, root)

    payload = json.loads((root / "benchmark_readiness.json").read_text(encoding="utf-8"))
    markdown = (root / "benchmark_readiness.md").read_text(encoding="utf-8")
    assert payload["benchmark_name"] == "alzheimers-eight-target-readiness"
    assert "Stage 17 — Alzheimer’s Eight-Target Benchmark Readiness Report" in markdown
    assert "readiness status only" in markdown


def test_no_benchmark_performance_values_are_emitted(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)
    payload = report.model_dump(mode="json")
    serialized = json.dumps(payload, sort_keys=True).lower()

    assert "ligand_box_coverage" not in serialized
    assert "policy_comparison" not in serialized
    assert "ranking_score" not in serialized
    assert "stage8_passed" not in serialized


def test_deterministic_report_ordering(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)

    report = evaluate_alzheimers_benchmark_readiness(benchmark_root=root)

    assert [item.target_id for item in report.per_target_readiness] == sorted(
        ALZHEIMERS8_TARGET_IDS
    )


def test_malformed_metadata_handling(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    (root / "targets" / "bace1" / "metadata" / "target.json").write_text(
        "{not-json",
        encoding="utf-8",
    )

    with pytest.raises(AlzheimerBenchmarkReadinessError, match="not valid JSON"):
        evaluate_alzheimers_benchmark_readiness(benchmark_root=root)


def test_cli_writes_expected_files(tmp_path: Path) -> None:
    root = write_benchmark(tmp_path)
    command = [
        sys.executable,
        "scripts/check_stage17_alzheimers_benchmark_readiness.py",
        "--benchmark-root",
        str(root),
        "--generated-at",
        "2026-07-28T00:00:00Z",
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert "Ready for Stage 8: 0" in completed.stdout
    assert (root / "benchmark_readiness.json").exists()
    assert (root / "benchmark_readiness.md").exists()


def test_unchanged_production_and_policy_behavior_by_import_boundary() -> None:
    tree = ast.parse(
        Path("src/pocket_platform/evaluation/alzheimers_benchmark_readiness.py").read_text(
            encoding="utf-8"
        )
    )
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)

    forbidden = {
        "httpx",
        "requests",
        "subprocess",
        "pocket_platform.validation",
        "pocket_platform.matching",
        "pocket_platform.ranking",
        "pocket_platform.grid",
        "pocket_platform.fpocket",
    }
    assert not forbidden & set(imports)


def write_benchmark(tmp_path: Path) -> Path:
    root = tmp_path / "alzheimers-8"
    root.mkdir()
    manifest = {
        "benchmark_name": "alzheimers-eight-target-readiness",
        "benchmark_version": "test",
        "milestone": ALZHEIMERS_STAGE17_MILESTONE,
        "benchmark_date": "2026-07-28",
        "target_count": 8,
        "target_ids": sorted(ALZHEIMERS8_TARGET_IDS),
        "policy_set": ["baseline_hard_threshold", "recall_driven", "mmef"],
        "data_scope": "readiness_metadata_only",
        "notes": ["fixture readiness metadata only"],
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    for target_id in ALZHEIMERS8_TARGET_IDS:
        target_root = root / "targets" / target_id
        for folder in ("metadata", "literature", "structure", "stage8", "validation", "results"):
            (target_root / folder).mkdir(parents=True, exist_ok=True)
        (target_root / "metadata" / "target.json").write_text(
            json.dumps(_target_payload(target_id), indent=2, sort_keys=True),
            encoding="utf-8",
        )
    return root


def _target_payload(target_id: str) -> dict[str, object]:
    return {
        "target_id": target_id,
        "target_name": None,
        "gene_symbol": target_id.upper(),
        "protein_class": None,
        "uniprot_id": None,
        "preferred_pdb": None,
        "preferred_chain": None,
        "preferred_ligand": None,
        "expected_validation_type": None,
        "structure_status": "missing",
        "literature_status": "missing",
        "stage8_status": "not_started",
        "benchmark_status": "placeholder",
        "notes": "fixture placeholder",
        "source_provenance": [
            {
                "metadata_source": "fixture",
                "structure_source": None,
                "literature_source": None,
                "date_recorded": "2026-07-28",
                "recorded_by": "pytest",
                "verification_status": "placeholder",
            }
        ],
    }


def update_target(root: Path, target_id: str, **updates: object) -> None:
    path = root / "targets" / target_id / "metadata" / "target.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.update(updates)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def make_ready_inputs(root: Path, target_id: str) -> None:
    write_structure(root, target_id)
    write_pdf(root, target_id)


def write_structure(root: Path, target_id: str) -> None:
    (root / "targets" / target_id / "structure" / "structure.pdb").write_text(
        "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00 20.00           C\nEND\n",
        encoding="utf-8",
    )


def write_pdf(root: Path, target_id: str) -> None:
    (root / "targets" / target_id / "literature" / "article.pdf").write_bytes(b"%PDF-1.7\n")


def write_stage8(root: Path, target_id: str) -> None:
    stage8 = root / "targets" / target_id / "stage8"
    (stage8 / "stage8_metrics.json").write_text("{}", encoding="utf-8")
    (stage8 / "pipeline_state.json").write_text("{}", encoding="utf-8")


def _target(
    report: AlzheimerBenchmarkReadinessReport,
    target_id: str,
):
    return next(item for item in report.per_target_readiness if item.target_id == target_id)
