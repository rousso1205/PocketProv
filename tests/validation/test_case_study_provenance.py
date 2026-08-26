from __future__ import annotations

import json
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_provenance import (
    reconcile_publication_case_study_provenance,
)


def test_reconciliation_marks_historical_failures_without_changing_science(
    tmp_path: Path,
) -> None:
    config_path = _case_fixture(tmp_path, target_id="bace1-7b1e")
    case_root = config_path.parent
    _write_runtime(
        case_root,
        [
            ("literature_ingestion", "succeeded", None),
            ("evidence_consolidation", "failed", "refusing to write absolute paths"),
            ("explainable_ranking", "failed", "could not load evidence_geometry_metrics.json"),
            ("grid_generation", "failed", "could not load ranking_summary.json"),
            ("retrospective_validation", "failed", "upstream artifacts missing"),
        ],
    )
    before_ranking = _load_json(case_root / "ranking" / "ranking_summary.json")
    before_grid = _load_json(case_root / "grid" / "grid_summary.json")
    before_validation = _load_json(case_root / "validation" / "validation_summary.json")

    result = reconcile_publication_case_study_provenance(
        config_path=config_path,
        generated_at="2026-08-26T00:00:00+00:00",
    )

    assert result.scientific_outputs_unchanged is True
    assert result.reconciled_stage_count == 4
    runtime = _load_json(case_root / "runtime_summary.json")
    records = {record["stage_name"]: record for record in runtime["stage_runtimes"]}
    assert (
        records["grid_generation"]["reconciliation_status"]
        == "historical_failure_superseded_by_final_artifacts"
    )
    assert records["grid_generation"]["historical_execution_status"] == "failed"
    assert records["grid_generation"]["final_artifact_status"] == "complete"
    assert _load_json(case_root / "ranking" / "ranking_summary.json") == before_ranking
    assert _load_json(case_root / "grid" / "grid_summary.json") == before_grid
    assert _load_json(case_root / "validation" / "validation_summary.json") == before_validation


def test_reconciliation_report_and_summary_are_consistent(tmp_path: Path) -> None:
    config_path = _case_fixture(tmp_path, target_id="mapt-8uq7")
    case_root = config_path.parent
    _write_runtime(
        case_root,
        [
            ("literature_ingestion", "succeeded", None),
            ("evidence_extraction", "succeeded", None),
            ("evidence_consolidation", "succeeded", None),
            ("residue_mapping", "succeeded", None),
            ("fpocket_export", "succeeded", None),
            ("evidence_geometry_matching", "succeeded", None),
            ("explainable_ranking", "succeeded", None),
            ("grid_generation", "succeeded", None),
            ("retrospective_validation", "failed", "could not load validation_reference.json"),
            ("figure_export", "succeeded", None),
            ("case_study_report", "succeeded", None),
        ],
    )

    result = reconcile_publication_case_study_provenance(
        config_path=config_path,
        generated_at="2026-08-26T00:00:00+00:00",
    )

    summary = _load_json(result.case_study_summary_path)
    report = result.case_study_report_path.read_text(encoding="utf-8")
    audit = _load_json(result.audit_path)
    runtime = _load_json(result.runtime_summary_path)
    assert summary["ranking"]["selected_pocket_id"] == "pocket20"
    assert summary["grid"]["selected_pocket_id"] == "pocket20"
    assert summary["retrospective_validation"]["selected_pocket"] == "pocket20"
    assert summary["retrospective_validation"]["ligand_best_candidate"] == "pocket4"
    assert summary["retrospective_validation"]["selected_pocket_equals_ligand_best"] is False
    assert summary["provenance_reconciliation"]["scientific_outputs_unchanged"] is True
    assert "Provenance Reconciliation" in report
    assert "retrospective_validation" in report
    assert (
        runtime["stage_runtimes"][8]["reconciliation_status"]
        == "historical_failure_superseded_by_final_artifacts"
    )
    assert audit["scientific_outputs_unchanged"] is True
    assert audit["scientific_files_sha256_before"] == audit["scientific_files_sha256_after"]
    assert str(tmp_path).replace("\\", "/") not in report.replace("\\", "/")


def _case_fixture(tmp_path: Path, *, target_id: str) -> Path:
    case_root = tmp_path / "case"
    case_root.mkdir()
    config = gsk3b_8vme_case_study_config().model_copy(
        update={
            "case_study_id": target_id,
            "case_study_root": "case",
            "requested_pdb": "7B1E",
            "structure_path": "input/7B1E.pdb",
            "literature_pdf_paths": ["input/article1.pdf"],
            "literature_files": ["input/article1.pdf"],
            "target_config": gsk3b_8vme_case_study_config().target_config.model_copy(
                update={"target_id": target_id, "target_name": "Fixture target"},
            ),
        },
        deep=True,
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    _write_core_artifacts(case_root, target_id=target_id)
    return config_path


def _write_core_artifacts(case_root: Path, *, target_id: str) -> None:
    _write_json(
        case_root / "literature" / "literature_processing_summary.json",
        {"target_id": target_id, "pdfs_successfully_parsed": 1, "warnings": []},
    )
    _write_json(
        case_root / "evidence" / "evidence_extraction_summary.json",
        {"target_id": target_id, "target_attributed_evidence_records": 2, "warnings": []},
    )
    _write_json(
        case_root / "evidence" / "evidence_consolidation_summary.json",
        {"target_id": target_id, "unique_normalized_residue_positions": 2, "warnings": []},
    )
    _write_json(
        case_root / "mapping" / "mapping_summary.json",
        {
            "target_id": target_id,
            "total_unique_literature_residues": 2,
            "mapped_residues": 2,
            "ambiguous_residues": 0,
            "identity_mismatches": 0,
            "unmapped_residues": 0,
            "mapping_rate": 1.0,
            "warnings": [],
        },
    )
    _write_json(case_root / "mapping" / "residue_mapping.json", {"records": []})
    _write_json(case_root / "mapping" / "structure_summary.json", {"warnings": []})
    _write_json(
        case_root / "fpocket" / "fpocket_summary.json",
        {
            "target_id": target_id,
            "fpocket_execution_success": True,
            "total_pockets_detected": 2,
            "warnings": [],
        },
    )
    _write_json(case_root / "fpocket" / "fpocket_candidates.json", {"candidates": []})
    _write_json(
        case_root / "matching" / "evidence_geometry_summary.json",
        {
            "target_id": target_id,
            "maximum_recall": 0.4,
            "maximum_precision": 0.8,
            "maximum_jaccard": 0.3,
            "rankable_candidates": 1,
            "total_fpocket_candidates": 2,
            "warnings": [],
        },
    )
    _write_json(case_root / "matching" / "evidence_geometry_metrics.json", {"records": []})
    _write_json(
        case_root / "ranking" / "ranking_summary.json",
        {
            "target_id": target_id,
            "selected_pocket_id": "pocket20",
            "selected_ranking_score": 0.5,
            "rankable_candidates": 1,
            "accepted_candidates": 0,
            "warnings": [],
        },
    )
    _write_json(case_root / "ranking" / "ranking_table.json", {"records": []})
    _write_json(
        case_root / "grid" / "grid_summary.json",
        {
            "target_id": target_id,
            "selected_pocket_id": "pocket20",
            "final_grid_point_count": 217,
            "grid_center": {"x": 1.0, "y": 2.0, "z": 3.0},
            "grid_dimensions": {"x": 4.0, "y": 5.0, "z": 6.0},
            "warnings": [],
        },
    )
    _write_json(case_root / "grid" / "grid_points.json", {"points": [[1.0, 2.0, 3.0]]})
    _write_json(case_root / "grid" / "docking_box.json", {"center": [1.0, 2.0, 3.0]})
    _write_json(
        case_root / "validation" / "validation_summary.json",
        {
            "target_id": target_id,
            "selected_pocket": "pocket20",
            "ligand_best_candidate": "pocket4",
            "selected_pocket_equals_ligand_best": False,
            "selected_pocket_ligand_coverage": {"value": 0.0, "reason": None},
            "grid_ligand_coverage": {"value": 0.0, "reason": None},
            "warnings": ["retrospective_validation_only"],
        },
    )
    _write_json(case_root / "figures" / "figure_asset_summary.json", {"target_id": target_id})
    (case_root / "case_study_report.md").write_text("old report", encoding="utf-8")
    _write_json(case_root / "case_study_summary.json", {"target": {"target_id": target_id}})


def _write_runtime(
    case_root: Path,
    records: list[tuple[str, str, str | None]],
) -> None:
    _write_json(
        case_root / "runtime_summary.json",
        {
            "target_id": "fixture",
            "generated_at": "2026-08-25T00:00:00+00:00",
            "total_runtime_seconds": 1.0,
            "input_pdf_count": 1,
            "generated_artifact_count": 1,
            "platform": {"python": "3.13", "system": "Windows"},
            "stage_runtimes": [
                {
                    "stage_name": stage_name,
                    "status": status,
                    "duration_seconds": 0.1,
                    "warning": warning,
                }
                for stage_name, status, warning in records
            ],
        },
    )


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _load_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))
