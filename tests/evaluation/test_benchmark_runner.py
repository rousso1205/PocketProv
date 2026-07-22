from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from pocket_platform.evaluation.benchmark_runner import (
    BenchmarkRunnerError,
    OutputExistsError,
    run_policy_benchmark,
)

FIXTURE_DIR = Path("tests/fixtures/evaluation/stage9c")


def test_benchmark_runner_integrates_all_policies(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json", "strict_pass.json"])

    result = run_policy_benchmark(
        manifest_path=manifest,
        output_root=tmp_path / "out",
        benchmark_id="pilot",
    )

    assert result.technical_success is True
    assert result.scientific_interpretation_ready is True
    assert len(result.candidate_records) == 2
    high_low = next(item for item in result.candidate_records if item.candidate_id == "pocket81")
    assert high_low.baseline_decision.eligible_for_ranking is False
    assert high_low.recall_decision.eligible_for_ranking is True
    assert high_low.mmef_decision.eligible_for_ranking is True
    assert high_low.mmef_decision.strictly_accepted is False
    assert result.benchmark_summary is not None
    assert result.benchmark_summary.mmef_eligible_count == 2


def test_per_target_and_per_class_summaries(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json", "strict_pass.json", "zero_contact.json"])

    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")

    assert len(result.target_summaries) == 3
    assert result.benchmark_summary is not None
    classes = {item.target_class for item in result.benchmark_summary.per_class_summaries}
    assert classes == {"gpcr", "kinase", "protease"}


def test_disagreement_and_indeterminate_reporting(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json", "missing_metric.json"])

    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")

    assert result.benchmark_summary is not None
    assert result.benchmark_summary.policy_disagreement_rate > 0
    assert result.benchmark_summary.indeterminate_rate > 0
    disagreements = (tmp_path / "out" / "fixture-benchmark" / "policy_disagreements.csv")
    assert "pocket81" in disagreements.read_text(encoding="utf-8")


def test_strict_adapter_mode_aborts_on_failure(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["invalid_shape.json"])

    with pytest.raises(BenchmarkRunnerError, match="candidate evidence validation failed"):
        run_policy_benchmark(
            manifest_path=manifest,
            output_root=tmp_path / "out",
            strict_adapter_mode=True,
        )


def test_non_strict_adapter_mode_preserves_failure(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["invalid_shape.json", "strict_pass.json"])

    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")

    assert len(result.adapter_failures) == 1
    assert result.benchmark_summary is not None
    assert result.benchmark_summary.benchmark_status == "partial"
    failure_payload = json.loads(
        (tmp_path / "out" / "fixture-benchmark" / "adapter_failures.json").read_text(
            encoding="utf-8"
        )
    )
    assert failure_payload[0]["target_id"] == "invalid"


def test_manifest_target_mismatch_is_adapter_failure(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json"])
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["targets"][0]["target_id"] = "wrong-target"
    manifest.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")

    assert len(result.adapter_failures) == 1
    assert "target_id" in result.adapter_failures[0].reason
    assert result.candidate_records == []


def test_dry_run_writes_no_files(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json"])

    result = run_policy_benchmark(
        manifest_path=manifest,
        output_root=tmp_path / "out",
        dry_run=True,
    )

    assert result.dry_run is True
    assert result.planned_targets
    assert not (tmp_path / "out").exists()


def test_overwrite_protection(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json"])
    output = tmp_path / "out"
    run_policy_benchmark(manifest_path=manifest, output_root=output)

    with pytest.raises(OutputExistsError):
        run_policy_benchmark(manifest_path=manifest, output_root=output)


def test_deterministic_json_csv_markdown_and_atomic_outputs(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["mixed.json"])
    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")
    out = result.output_directory
    assert out is not None

    first = (out / "candidate_policy_decisions.json").read_text(encoding="utf-8")
    run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out", overwrite=True)
    second = (out / "candidate_policy_decisions.json").read_text(encoding="utf-8")

    assert first == second
    assert (out / "candidate_policy_decisions.csv").read_text(encoding="utf-8").splitlines()[0]
    assert "benchmark_policy_ordering" in (out / "benchmark_policy_summary.md").read_text(
        encoding="utf-8"
    )
    assert not list(out.glob("tmp*"))


def test_empty_disagreement_csv_preserves_headers(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["strict_pass.json"])

    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")
    out = result.output_directory
    assert out is not None

    lines = (out / "policy_disagreements.csv").read_text(encoding="utf-8").splitlines()

    assert lines == [
        (
            "target_id,target_class,candidate_id,literature_pocket_id,valid_contact_count,"
            "unique_recall,precision,jaccard,mapping_provenance_complete,"
            "evidence_provenance_complete,fatal_ambiguity,baseline_state,"
            "baseline_eligible,baseline_strict,recall_state,recall_eligible,recall_strict,"
            "mmef_state,mmef_eligible,mmef_strict,policies_agree,disagreement_summary"
        )
    ]


def test_best_candidate_uses_policy_specific_ordering(tmp_path: Path) -> None:
    evidence = {
        "schema_version": "stage9c-normalized-evidence-v1",
        "target": {
            "target_id": "target-policy-order",
            "target_name": "Policy order",
            "target_class": "kinase",
        },
        "candidates": [
            candidate_payload(
                candidate_id="recall-only-best",
                unique_recall=1.0,
                precision=0.1,
                jaccard=0.1,
            ),
            candidate_payload(
                candidate_id="mmef-best",
                unique_recall=0.8,
                precision=0.3,
                jaccard=0.1,
            ),
        ],
    }
    manifest = write_manifest_payloads(tmp_path, [("policy_order.json", evidence)])

    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")

    summary = result.target_summaries[0]
    assert summary.best_candidate_by_policy["recall_driven"] == "recall-only-best"
    assert summary.best_candidate_by_policy["mmef"] == "mmef-best"


def test_no_absolute_paths_in_outputs(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json"])
    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")
    out = result.output_directory
    assert out is not None

    combined = "\n".join(path.read_text(encoding="utf-8") for path in out.iterdir())

    assert str(tmp_path) not in combined


def test_tmp_path_only_output(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, ["high_low.json"])
    result = run_policy_benchmark(manifest_path=manifest, output_root=tmp_path / "out")

    assert result.output_directory is not None
    assert result.output_directory.is_relative_to(tmp_path)
    assert not (tmp_path / "data" / "benchmark").exists()
    assert not (tmp_path / "data" / "validation").exists()
    assert not (tmp_path / "runs").exists()


def test_import_boundary_enforcement() -> None:
    forbidden = {
        "pocket_platform.orchestration",
        "pocket_platform.matching",
        "pocket_platform.ranking",
        "pocket_platform.grid",
        "pocket_platform.validation",
        "pocket_platform.fpocket",
        "pocket_platform.literature",
    }
    for path in Path("src/pocket_platform/evaluation").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module)
        assert not any(
            module == forbidden_module or module.startswith(f"{forbidden_module}.")
            for module in imports
            for forbidden_module in forbidden
        ), path


def write_manifest(tmp_path: Path, evidence_names: list[str]) -> Path:
    payloads = []
    for name in evidence_names:
        payload = json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))
        payloads.append((name, payload))
    return write_manifest_payloads(tmp_path, payloads)


def write_manifest_payloads(tmp_path: Path, evidence_payloads: list[tuple[str, dict]]) -> Path:
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    targets = []
    for name, payload in evidence_payloads:
        destination = evidence_dir / name
        destination.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        target = payload["target"]
        targets.append(
            {
                "target_id": target["target_id"],
                "target_name": target["target_name"],
                "target_class": target["target_class"],
                "evidence_path": f"evidence/{name}",
                "benchmark_split": "pilot",
            }
        )
    manifest = {
        "benchmark_id": "fixture-benchmark",
        "targets": targets,
        "baseline_thresholds": threshold_payload(),
        "recall_thresholds": threshold_payload(minimum_precision=0.0),
        "mmef_thresholds": threshold_payload(),
        "output_root": "results",
        "metadata": {},
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return path


def threshold_payload(**overrides) -> dict:
    payload = {
        "minimum_unique_recall": 0.75,
        "minimum_precision": 0.2,
        "minimum_jaccard": 0.5,
        "maximum_contact_distance": 12.0,
        "minimum_valid_contact_count": 1,
        "require_mapping_provenance": True,
        "require_evidence_provenance": True,
        "reject_fatal_ambiguity": True,
    }
    payload.update(overrides)
    return payload


def candidate_payload(
    *,
    candidate_id: str,
    unique_recall: float,
    precision: float,
    jaccard: float,
) -> dict:
    return {
        "candidate_id": candidate_id,
        "candidate_residue_count": 20,
        "chain_ambiguity": False,
        "evidence_provenance_complete": True,
        "existing_match_rejection_reasons": [],
        "jaccard": jaccard,
        "literature_pocket_id": "lit-pocket-1",
        "mapping_provenance_complete": True,
        "matched_unique_residue_count": 8,
        "maximum_contact_distance": 3.0,
        "median_contact_distance": 1.0,
        "minimum_contact_distance": 0.0,
        "precision": precision,
        "total_unique_literature_residue_count": 8,
        "unique_recall": unique_recall,
        "unresolved_fatal_ambiguity": False,
        "valid_contact_count": 8,
    }
