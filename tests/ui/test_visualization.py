from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from pocket_platform.ui.visualization import (
    RetrospectiveLigandAtom,
    ViewerOptions,
    build_pocket_viewer_html,
    load_retrospective_ligand_atoms,
)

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
    assert "retrospective_ligand_atoms" not in result.layer_counts
    assert "3Dmol" in result.html


def test_ligand_overlay_default_off() -> None:
    result = build_pocket_viewer_html(
        pdb_text=PDB_WITH_LIGAND,
        complete_report=_report(),
        selected_result_id="pocket1",
        retrospective_ligand_atoms=[
            RetrospectiveLigandAtom(
                atom_name="C1",
                resname="MRI",
                chain_id="A",
                residue_number=401,
                x=3.0,
                y=4.0,
                z=5.0,
                element="C",
            )
        ],
    )

    assert ViewerOptions().show_retrospective_ligand is False
    assert "retrospective_ligand_atoms" not in result.layer_counts
    assert "retrospective/post-hoc ligand only" not in result.html


def test_ligand_atoms_loaded_from_pdb_hetatm() -> None:
    result = load_retrospective_ligand_atoms(
        pdb_text=PDB_WITH_LIGAND,
        metadata={"known_ligand_resnames": ["MRI"], "excluded_hetero_resnames": ["HOH"]},
    )

    assert [atom.resname for atom in result.atoms] == ["MRI", "MRI"]
    assert [atom.atom_name for atom in result.atoms] == ["C1", "O1"]
    assert result.atoms[0].chain_id == "A"
    assert result.atoms[0].residue_number == 401
    assert not result.warnings


def test_excluded_hetero_names_ignored_even_if_known() -> None:
    result = load_retrospective_ligand_atoms(
        pdb_text=PDB_WITH_LIGAND,
        metadata={"known_ligand_resnames": ["MRI", "HOH"], "excluded_hetero_resnames": ["HOH"]},
    )

    assert [atom.resname for atom in result.atoms] == ["MRI", "MRI"]


def test_missing_ligand_metadata_gives_warning() -> None:
    result = load_retrospective_ligand_atoms(pdb_text=PDB_WITH_LIGAND, metadata={})

    assert result.atoms == []
    assert result.warnings == ["retrospective_ligand_metadata_unavailable"]


def test_missing_ligand_atoms_gives_warning() -> None:
    result = load_retrospective_ligand_atoms(
        pdb_text=PDB_TEXT,
        metadata={"known_ligand_resnames": ["MRI"], "excluded_hetero_resnames": []},
    )

    assert result.atoms == []
    assert "retrospective_ligand_atoms_unavailable" in result.warnings


def test_ligand_layer_labelled_retrospective_only() -> None:
    ligand = load_retrospective_ligand_atoms(
        pdb_text=PDB_WITH_LIGAND,
        metadata={"known_ligand_resnames": ["MRI"], "excluded_hetero_resnames": ["HOH"]},
    )
    result = build_pocket_viewer_html(
        pdb_text=PDB_WITH_LIGAND,
        complete_report=_report(),
        selected_result_id="pocket1",
        options=ViewerOptions(show_retrospective_ligand=True),
        retrospective_ligand_atoms=ligand.atoms,
    )

    assert result.layer_counts["retrospective_ligand_atoms"] == 2
    assert "retrospective/post-hoc ligand only" in result.html


def test_ligand_data_does_not_change_ranking_or_policy_fields() -> None:
    report = _report()
    before = deepcopy(report)
    ligand = load_retrospective_ligand_atoms(
        pdb_text=PDB_WITH_LIGAND,
        metadata={"known_ligand_resnames": ["MRI"], "excluded_hetero_resnames": []},
    )

    result = build_pocket_viewer_html(
        pdb_text=PDB_WITH_LIGAND,
        complete_report=report,
        selected_result_id="pocket1",
        options=ViewerOptions(show_retrospective_ligand=True),
        retrospective_ligand_atoms=ligand.atoms,
    )

    assert result.selected_result_id == "pocket1"
    assert report == before


def test_viewer_layer_toggles_can_hide_existing_layers() -> None:
    result = build_pocket_viewer_html(
        pdb_text=PDB_TEXT,
        complete_report=_report(),
        selected_result_id="pocket1",
        options=ViewerOptions(
            show_protein=False,
            show_accepted_literature_residues=False,
            show_selected_pocket_residues=False,
            show_alpha_spheres=False,
            show_grid_points=False,
        ),
    )

    assert result.selected_result_id == "pocket1"
    assert result.layer_counts == {}
    assert "grid_points_unavailable" not in result.warnings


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

    assert "retrospective_ligand_atoms_unavailable" in result.warnings


def test_no_fixed_radius_pocket_approximation_is_generated() -> None:
    result = build_pocket_viewer_html(
        pdb_text=PDB_TEXT,
        complete_report=_report(),
        selected_result_id="pocket1",
    )

    assert "fixed-radius" not in result.html.lower()
    assert result.layer_counts["alpha_spheres"] == 1


def test_ui_visualization_does_not_import_legacy_binding_pocket() -> None:
    source = Path("src/pocket_platform/ui/visualization.py").read_text(encoding="utf-8")

    assert "src.binding_pocket" not in source
    assert "binding_pocket" not in source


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


def _hetatm(
    serial: int,
    atom_name: str,
    resname: str,
    chain_id: str,
    residue_number: int,
    x: float,
    y: float,
    z: float,
    element: str,
) -> str:
    return (
        f"HETATM{serial:5d} {atom_name:<4} {resname:>3} {chain_id:1}"
        f"{residue_number:4d}    {x:8.3f}{y:8.3f}{z:8.3f}"
        f"{1.00:6.2f}{20.00:6.2f}          {element:>2}\n"
    )


PDB_WITH_LIGAND = (
    PDB_TEXT
    + _hetatm(3, "C1", "MRI", "A", 401, 3.0, 4.0, 5.0, "C")
    + _hetatm(4, "O1", "MRI", "A", 401, 4.0, 4.0, 5.0, "O")
    + _hetatm(5, "O", "HOH", "A", 501, 10.0, 10.0, 10.0, "O")
    + "END\n"
)
