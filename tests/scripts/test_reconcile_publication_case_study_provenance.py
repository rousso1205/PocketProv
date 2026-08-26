from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config


def test_reconcile_provenance_cli_writes_audit(tmp_path: Path) -> None:
    case_root = tmp_path / "case"
    case_root.mkdir()
    config = gsk3b_8vme_case_study_config().model_copy(
        update={"case_study_root": "case"},
        deep=True,
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    _write_minimal_complete_artifacts(case_root)

    result = subprocess.run(
        [
            sys.executable,
            "scripts/reconcile_publication_case_study_provenance.py",
            "--config",
            str(config_path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "scientific outputs unchanged: True" in result.stdout
    assert (case_root / "provenance_reconciliation.json").exists()


def _write_minimal_complete_artifacts(case_root: Path) -> None:
    files = {
        "literature/literature_processing_summary.json": {"warnings": []},
        "evidence/evidence_extraction_summary.json": {"warnings": []},
        "evidence/evidence_consolidation_summary.json": {"warnings": []},
        "mapping/mapping_summary.json": {"warnings": []},
        "mapping/residue_mapping.json": {"records": []},
        "mapping/structure_summary.json": {"warnings": []},
        "fpocket/fpocket_summary.json": {"warnings": []},
        "fpocket/fpocket_candidates.json": {"records": []},
        "matching/evidence_geometry_summary.json": {"warnings": []},
        "matching/evidence_geometry_metrics.json": {"records": []},
        "ranking/ranking_summary.json": {
            "selected_pocket_id": "pocket1",
            "warnings": [],
        },
        "ranking/ranking_table.json": {"records": []},
        "grid/grid_summary.json": {
            "selected_pocket_id": "pocket1",
            "final_grid_point_count": 1,
            "warnings": [],
        },
        "grid/grid_points.json": {"points": []},
        "grid/docking_box.json": {"center": []},
        "validation/validation_summary.json": {
            "selected_pocket": "pocket1",
            "ligand_best_candidate": "pocket1",
            "selected_pocket_equals_ligand_best": True,
            "warnings": [],
        },
        "figures/figure_asset_summary.json": {"panels": []},
        "case_study_summary.json": {"target": {}},
        "runtime_summary.json": {
            "target_id": "gsk3b-8vme",
            "generated_at": "2026-08-26T00:00:00+00:00",
            "total_runtime_seconds": 1.0,
            "input_pdf_count": 1,
            "generated_artifact_count": 1,
            "platform": {"python": "3.13"},
            "stage_runtimes": [
                {
                    "stage_name": "retrospective_validation",
                    "status": "failed",
                    "duration_seconds": 0.1,
                    "warning": "old failure",
                }
            ],
        },
    }
    for relative, payload in files.items():
        path = case_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
    (case_root / "case_study_report.md").write_text("old", encoding="utf-8")
