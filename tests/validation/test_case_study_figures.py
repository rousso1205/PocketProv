from __future__ import annotations

import json
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_figures import run_case_study_figure_export


def test_figure_export_writes_pymol_panels_with_palette(tmp_path: Path) -> None:
    config_path = _write_config(tmp_path)
    _write_minimal_artifacts(tmp_path / "case")

    result = run_case_study_figure_export(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    panel_b = (
        result.figures_root / "panel_b_literature_structure_correspondence.pml"
    ).read_text("utf-8")
    panel_f = (result.figures_root / "panel_f_retrospective_validation.pml").read_text("utf-8")
    assert "color gray80, protein" in panel_b
    assert "color red, literature_correspondence" in panel_b
    assert "Ambiguous equivalent-chain correspondences" in panel_b
    assert "CAMERA: set the same camera matrix" in panel_b
    assert "color magenta, retrospective_ligand" in panel_f
    assert "Retrospective ligand overlay only" in panel_f
    assert (result.figures_root / "supplementary_mapping_flow.mmd").exists()
    assert (result.figures_root / "supplementary_mapping_notes.md").exists()
    assert str(tmp_path).replace("\\", "/") not in panel_b.replace("\\", "/")


def test_figure_export_reports_missing_layers_as_unavailable(tmp_path: Path) -> None:
    config_path = _write_config(tmp_path)

    result = run_case_study_figure_export(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert "fpocket_candidates_unavailable" in result.summary.warnings
    assert "retrospective_ligand_reference_unavailable" in result.summary.warnings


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


def _write_minimal_artifacts(case_root: Path) -> None:
    (case_root / "input").mkdir(exist_ok=True)
    (case_root / "input" / "8VME.pdb").write_text("HEADER    FIXTURE\n", encoding="utf-8")
    (case_root / "mapping").mkdir(exist_ok=True)
    (case_root / "mapping" / "residue_mapping.json").write_text(
        json.dumps(
            {
                "mappings": [
                    {
                        "mapping_status": "mapped",
                        "mapped_chain_id": "A",
                        "mapped_residue_number": 96,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (case_root / "fpocket").mkdir(exist_ok=True)
    (case_root / "fpocket" / "fpocket_candidates.json").write_text(
        json.dumps({"candidates": [{"pocket_id": "pocket1"}]}),
        encoding="utf-8",
    )
    (case_root / "ranking").mkdir(exist_ok=True)
    (case_root / "ranking" / "ranking_summary.json").write_text(
        json.dumps({"selected_pocket_id": "pocket1"}),
        encoding="utf-8",
    )
    (case_root / "grid").mkdir(exist_ok=True)
    (case_root / "grid" / "grid_points.pdb").write_text(
        "HETATM    1  C   GRD A   1       1.000   2.000   3.000  1.00  0.00           C\n",
        encoding="utf-8",
    )
    (case_root / "validation").mkdir(exist_ok=True)
    (case_root / "validation" / "validation_reference.json").write_text(
        json.dumps(
            {
                "ligand": {
                    "residue_name": "LIG",
                    "chain_id": "A",
                    "residue_number": 401,
                }
            }
        ),
        encoding="utf-8",
    )
