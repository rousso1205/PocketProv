from __future__ import annotations

import json
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_report import run_case_study_report_generation


def test_report_generation_writes_factual_markdown_and_summary(tmp_path: Path) -> None:
    config_path = _write_config(tmp_path)
    case_root = tmp_path / "case"
    _write_json(case_root / "ranking" / "ranking_summary.json", {"selected_pocket_id": "pocket1"})
    _write_json(case_root / "grid" / "grid_summary.json", {"final_grid_point_count": 42})

    result = run_case_study_report_generation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    markdown = result.report_path.read_text("utf-8")
    assert "Ranking scores are scores, not probabilities." in markdown
    assert "Retrospective ligand data is validation-only." in markdown
    assert "selected_pocket_id: pocket1" in markdown
    assert "Residue Mapping Audit" in markdown
    assert str(tmp_path).replace("\\", "/") not in markdown.replace("\\", "/")
    summary = json.loads(result.summary_path.read_text("utf-8"))
    assert summary["target"]["target_id"] == "gsk3b-8vme"
    audit_table = case_root / "mapping" / "mapping_audit_table.csv"
    audit_notes = case_root / "mapping" / "mapping_method_notes.md"
    assert audit_table.exists()
    assert audit_notes.exists()
    assert "ambiguous residues are retained" in audit_notes.read_text("utf-8")


def _write_config(tmp_path: Path) -> Path:
    case_root = tmp_path / "case"
    case_root.mkdir()
    config = gsk3b_8vme_case_study_config().model_copy(
        update={"case_study_root": "case"},
        deep=True,
    )
    path = case_root / "case_study_config.json"
    path.write_text(config.to_json_text(), encoding="utf-8")
    return path


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
