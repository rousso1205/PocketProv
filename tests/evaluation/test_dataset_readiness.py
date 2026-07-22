from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pocket_platform.evaluation.dataset_readiness import (
    DatasetReadinessError,
    evaluate_dataset_readiness,
    write_readiness_outputs,
)
from pocket_platform.evaluation.dataset_readiness_models import (
    OverallReadinessStatus,
    TargetReadinessStatus,
)


def test_complete_target_marked_ready(tmp_path: Path) -> None:
    manifest = write_dataset(tmp_path, complete=True)

    report = evaluate_dataset_readiness(
        manifest_path=manifest,
        stage8_source_path=write_stage8_source(tmp_path),
    )

    assert report.overall_status == OverallReadinessStatus.ALL_TARGETS_READY
    assert report.targets[0].status == TargetReadinessStatus.READY
    assert report.targets[0].no_expected_residues_in_manifest is True
    assert report.targets[0].no_ligand_data_in_production_manifest is True


def test_missing_structure_detected(tmp_path: Path) -> None:
    manifest = write_dataset(tmp_path, complete=True, omit_structure=True)

    report = evaluate_dataset_readiness(
        manifest_path=manifest,
        stage8_source_path=write_stage8_source(tmp_path),
    )

    assert report.targets[0].status == TargetReadinessStatus.MISSING_STRUCTURE
    assert "targets/target-1/structure/target.pdb" in report.targets[0].missing_inputs


def test_missing_pdf_detected(tmp_path: Path) -> None:
    manifest = write_dataset(tmp_path, complete=True, omit_article=True)

    report = evaluate_dataset_readiness(
        manifest_path=manifest,
        stage8_source_path=write_stage8_source(tmp_path),
    )

    assert report.targets[0].status == TargetReadinessStatus.MISSING_FULL_TEXT
    assert "targets/target-1/literature/article.pdf" in report.targets[0].missing_inputs


def test_missing_stage8_artifacts_detected(tmp_path: Path) -> None:
    manifest = write_dataset(tmp_path, complete=True, omit_stage8=True)

    report = evaluate_dataset_readiness(
        manifest_path=manifest,
        stage8_source_path=write_stage8_source(tmp_path),
    )

    assert report.targets[0].status == TargetReadinessStatus.MISSING_STAGE8_OUTPUT
    assert "targets/target-1/stage8/stage8_metrics.json" in report.targets[0].missing_inputs
    assert "targets/target-1/stage8/pipeline_state.json" in report.targets[0].missing_inputs


def test_manifest_rejects_absolute_paths(tmp_path: Path) -> None:
    manifest = write_dataset(tmp_path, complete=True)
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["targets"][0]["structure_path"] = str(tmp_path / "target.pdb")
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(DatasetReadinessError, match="must be relative"):
        evaluate_dataset_readiness(manifest_path=manifest)


def test_readiness_outputs_are_deterministic(tmp_path: Path) -> None:
    manifest = write_dataset(tmp_path, complete=True)
    report = evaluate_dataset_readiness(
        manifest_path=manifest,
        stage8_source_path=write_stage8_source(tmp_path),
    )

    out = tmp_path / "reports"
    write_readiness_outputs(report, out)
    first_json = (out / "readiness_report.json").read_text(encoding="utf-8")
    first_md = (out / "readiness_report.md").read_text(encoding="utf-8")
    write_readiness_outputs(report, out)

    assert first_json == (out / "readiness_report.json").read_text(encoding="utf-8")
    assert first_md == (out / "readiness_report.md").read_text(encoding="utf-8")
    assert str(tmp_path) not in first_json
    assert "No GROBID, Ollama, Docker, Fpocket, or network downloads" in first_md


def test_stage8_coupling_review_detects_target_constants(tmp_path: Path) -> None:
    manifest = write_dataset(tmp_path, complete=True)
    stage8 = write_stage8_source(tmp_path, constants=True)

    report = evaluate_dataset_readiness(manifest_path=manifest, stage8_source_path=stage8)

    assert report.stage8_coupling.status == "partially_generic_with_target_constants"
    assert "TARGET_NAME" in report.stage8_coupling.target_specific_constants


def test_cli_success_and_windows_paths(tmp_path: Path) -> None:
    manifest = write_dataset(tmp_path, complete=True)
    output = Path(str(tmp_path / "out"))
    command = [
        sys.executable,
        "scripts/check_stage9e_dataset_readiness.py",
        "--manifest",
        str(manifest),
        "--output-directory",
        str(output),
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert "Overall status:" in completed.stdout
    assert (output / "readiness_report.json").exists()


def test_no_external_service_or_production_imports() -> None:
    tree = ast.parse(Path("src/pocket_platform/evaluation/dataset_readiness.py").read_text())
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)

    forbidden = {"httpx", "requests", "subprocess", "pocket_platform.validation"}
    assert not forbidden & set(imports)


def write_dataset(
    tmp_path: Path,
    *,
    complete: bool,
    omit_structure: bool = False,
    omit_article: bool = False,
    omit_stage8: bool = False,
) -> Path:
    target_root = tmp_path / "targets" / "target-1"
    for folder in ("structure", "literature", "stage8", "metadata", "validation"):
        (target_root / folder).mkdir(parents=True, exist_ok=True)
    if complete and not omit_structure:
        (target_root / "structure" / "target.pdb").write_text("ATOM\nEND\n", encoding="utf-8")
    if complete and not omit_article:
        (target_root / "literature" / "article.pdf").write_bytes(b"%PDF-1.7\n")
    (target_root / "literature" / "article_metadata.json").write_text(
        json.dumps({"full_text_status": "declared_full_text"}),
        encoding="utf-8",
    )
    if complete and not omit_stage8:
        (target_root / "stage8" / "stage8_metrics.json").write_text("{}", encoding="utf-8")
        (target_root / "stage8" / "pipeline_state.json").write_text("{}", encoding="utf-8")
    (target_root / "metadata" / "target.json").write_text("{}", encoding="utf-8")
    (target_root / "metadata" / "provenance.json").write_text("{}", encoding="utf-8")
    (target_root / "validation" / "readiness.json").write_text(
        json.dumps(
            {
                "post_hoc_validation_available": False,
                "benchmark_residues_supplied": False,
                "ligand_validation_supplied": False,
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    manifest = {
        "benchmark_id": "stage9e-fixture",
        "targets": [
            {
                "target_id": "target-1",
                "target_name": "Target 1",
                "gene_symbol": "TST1",
                "target_class": "kinase",
                "pdb_id": "1ABC",
                "structure_path": "targets/target-1/structure/target.pdb",
                "article_path": "targets/target-1/literature/article.pdf",
                "article_metadata_path": "targets/target-1/literature/article_metadata.json",
                "stage8_output_path": "targets/target-1/stage8",
                "expected_site_type": "orthosteric",
                "dataset_status": "partially_ready",
                "enabled": True,
                "notes": "fixture",
            }
        ],
        "output_root": "results",
        "metadata": {},
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest_path


def write_stage8_source(tmp_path: Path, *, constants: bool = False) -> Path:
    source = tmp_path / "stage8.py"
    content = "def run_stage8_end_to_end_validation():\n    pass\n"
    if constants:
        content = 'TARGET_NAME = "GSK3B"\nGENE_SYMBOL = "GSK3B"\n' + content
    source.write_text(content, encoding="utf-8")
    return source
