from __future__ import annotations

from pocket_platform.ui.visualization import ViewerOptions, build_pocket_viewer_html

PDB_TEXT = """\
ATOM      1  CA  LYS A  85       0.000   0.000   0.000  1.00 20.00           C
ATOM      2  CA  ASP A 133       2.000   0.000   0.000  1.00 20.00           C
END
"""


def test_viewer_renders_selected_layers_from_report() -> None:
    result = build_pocket_viewer_html(
        pdb_text=PDB_TEXT,
        complete_report=_report(),
        selected_result_id="pocket1",
    )

    assert result.selected_result_id == "pocket1"
    assert result.layer_counts["selected_pocket_residues"] == 2
    assert result.layer_counts["accepted_literature_residues"] == 1
    assert result.layer_counts["alpha_spheres"] == 1
    assert result.layer_counts["grid_points"] == 2
    assert "3Dmol" in result.html


def test_alpha_sphere_and_grid_limits_are_reported() -> None:
    result = build_pocket_viewer_html(
        pdb_text=PDB_TEXT,
        complete_report=_report(),
        selected_result_id="pocket1",
        options=ViewerOptions(max_alpha_spheres=0, max_grid_points=1),
    )

    assert result.layer_counts["alpha_spheres"] == 0
    assert result.layer_counts["grid_points"] == 1
    assert "alpha_spheres_downsampled_for_browser_performance" in result.warnings
    assert "grid_points_downsampled_for_browser_performance" in result.warnings


def test_missing_selected_candidate_warns_without_fabricating_geometry() -> None:
    result = build_pocket_viewer_html(
        pdb_text=PDB_TEXT,
        complete_report=_report(),
        selected_result_id="missing-pocket",
    )

    assert "selected_candidate_unavailable" in result.warnings
    assert "alpha_spheres" not in result.layer_counts
    assert "selected_pocket_residues" not in result.layer_counts


def test_retrospective_ligand_layer_is_not_available_from_production_report() -> None:
    result = build_pocket_viewer_html(
        pdb_text=PDB_TEXT,
        complete_report=_report(),
        selected_result_id="pocket1",
        options=ViewerOptions(show_retrospective_ligand=True),
    )

    assert "retrospective_ligand_layer_not_available_from_complete_report" in result.warnings


def test_no_fixed_radius_pocket_approximation_is_generated() -> None:
    result = build_pocket_viewer_html(
        pdb_text=PDB_TEXT,
        complete_report=_report(),
        selected_result_id="pocket1",
    )

    assert "fixed-radius" not in result.html.lower()
    assert result.layer_counts["alpha_spheres"] == 1


def _report() -> dict[str, object]:
    residue_lys = {
        "chain_id": "A",
        "residue_name": "LYS",
        "residue_number": 85,
        "insertion_code": None,
    }
    residue_asp = {
        "chain_id": "A",
        "residue_name": "ASP",
        "residue_number": 133,
        "insertion_code": None,
    }
    return {
        "fpocket_result": {
            "candidates": [
                {
                    "candidate_id": "pocket1",
                    "residues": [residue_lys, residue_asp],
                    "alpha_spheres": [
                        {
                            "center": {"x": 1.0, "y": 1.0, "z": 1.0},
                            "radius_angstrom": 2.25,
                        }
                    ],
                }
            ]
        },
        "pocket_matches": [
            {
                "fpocket_candidate": {"candidate_id": "pocket1"},
                "contacts": [{"residue": residue_lys}],
            }
        ],
        "grid_results": [
            {
                "grid_id": "pocket1_grid",
                "source_pocket": {
                    "kind": "unmerged",
                    "selected_result_id": "pocket1",
                    "source_component_ids": ["pocket1"],
                },
                "points": [
                    {"coordinate": {"x": 0.0, "y": 0.0, "z": 0.0}, "is_retained": True},
                    {"coordinate": {"x": 1.5, "y": 0.0, "z": 0.0}, "is_retained": True},
                    {"coordinate": {"x": 3.0, "y": 0.0, "z": 0.0}, "is_retained": False},
                ],
            }
        ],
    }
