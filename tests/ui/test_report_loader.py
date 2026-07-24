from __future__ import annotations

import json
from pathlib import Path

import pytest

from pocket_platform.ui.report_loader import (
    ReportLoadError,
    artifact_link_groups,
    artifact_links,
    policy_summaries_from_stage9h,
    posthoc_summaries_from_stage9i,
    stage8_summary_from_directory,
)


def test_stage8_summary_from_directory(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "stage8_metrics.json",
        {
            "technical_success": True,
            "scientific_validation_passed": False,
            "fpocket_candidate_count": 83,
            "rankable_geometric_match_count": 21,
            "selected_result_id": "pocket1",
            "selected_pocket_kind": "unmerged",
            "final_grid_point_count": 498,
            "best_geometric_recall": 1.0,
            "best_geometric_precision": 0.32,
            "best_geometric_jaccard": 0.15,
        },
    )

    row = stage8_summary_from_directory("target-1", tmp_path, target_class="kinase")

    assert row.target_id == "target-1"
    assert row.target_class == "kinase"
    assert row.technical_success is True
    assert row.scientific_validation_passed is False
    assert row.selected_result_id == "pocket1"


def test_policy_summaries_from_stage9h(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "pilot_benchmark_summary.json",
        {
            "per_target_results": [
                {
                    "target_id": "target-1",
                    "target_class": "kinase",
                    "normalized_candidate_count": 10,
                    "baseline_eligible_count": 0,
                    "recall_eligible_count": 2,
                    "mmef_eligible_count": 0,
                    "policy_disagreement_rate": 0.2,
                    "warnings": ["diagnostic"],
                }
            ]
        },
    )

    rows = policy_summaries_from_stage9h(tmp_path)

    assert rows[0].target_id == "target-1"
    assert rows[0].recall_eligible_count == 2
    assert rows[0].warnings == ["diagnostic"]


def test_posthoc_summaries_from_stage9i(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "posthoc_validation_summary.json",
        {
            "targets": [
                {
                    "target_id": "target-1",
                    "target_class": "kinase",
                    "ligand_atom_count": 44,
                    "ligand_box_coverage": {"value": 0.5, "reason": None},
                    "ligand_grid_coverage": {"value": 0.4, "reason": None},
                    "alpha_sphere_coverage": {"value": 0.3, "reason": None},
                    "known_site_residue_recall": {"value": 1.0, "reason": None},
                }
            ]
        },
    )

    rows = posthoc_summaries_from_stage9i(tmp_path)

    assert rows[0].ligand_atom_count == 44
    assert rows[0].ligand_box_coverage == 0.5
    assert rows[0].known_site_residue_recall == 1.0


def test_artifact_links_lists_report_files(tmp_path: Path) -> None:
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "report.json").write_text("{}", encoding="utf-8")
    (tmp_path / "scratch.tmp").write_text("ignore", encoding="utf-8")

    rows = artifact_links(tmp_path)

    assert rows == [
        {
            "name": "report.json",
            "relative_path": "nested/report.json",
            "suffix": ".json",
            "artifact_type": "JSON report",
        }
    ]


def test_artifact_link_groups_by_file_type(tmp_path: Path) -> None:
    (tmp_path / "report.json").write_text("{}", encoding="utf-8")
    (tmp_path / "summary.md").write_text("# Summary", encoding="utf-8")
    (tmp_path / "grid.xyz").write_text("1\npoint\nX 0 0 0\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignore", encoding="utf-8")

    groups = artifact_link_groups(tmp_path)

    assert [row["name"] for row in groups["JSON report"]] == ["report.json"]
    assert [row["name"] for row in groups["Markdown report"]] == ["summary.md"]
    assert [row["name"] for row in groups["XYZ grid"]] == ["grid.xyz"]
    assert "notes.txt" not in str(groups)


def test_missing_json_raises_report_load_error(tmp_path: Path) -> None:
    with pytest.raises(ReportLoadError):
        policy_summaries_from_stage9h(tmp_path)


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
