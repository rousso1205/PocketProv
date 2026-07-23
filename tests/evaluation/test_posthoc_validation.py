from __future__ import annotations

import json
from pathlib import Path

import pytest

from pocket_platform.evaluation.posthoc_validation import (
    PosthocValidationError,
    extract_ligand_atoms_from_pdb,
    known_site_residue_recall,
    run_posthoc_validation,
)


def test_valid_ligand_extraction_from_pdb_hetatm(tmp_path: Path) -> None:
    pdb = tmp_path / "structure.pdb"
    pdb.write_text(
        "\n".join(
            [
                _hetatm("C1", "LIG", "A", 1, 1.0, 2.0, 3.0, "C"),
                _hetatm("O1", "HOH", "A", 2, 9.0, 9.0, 9.0, "O"),
            ]
        ),
        encoding="utf-8",
    )

    atoms = extract_ligand_atoms_from_pdb(
        pdb,
        known_ligand_resnames=["LIG"],
        excluded_hetero_resnames=["HOH"],
    )

    assert len(atoms) == 1
    assert atoms[0].resname == "LIG"
    assert atoms[0].x == 1.0


def test_excluded_hetero_names_ignored(tmp_path: Path) -> None:
    pdb = tmp_path / "structure.pdb"
    pdb.write_text(_hetatm("O1", "HOH", "A", 1, 0.0, 0.0, 0.0, "O"), encoding="utf-8")

    atoms = extract_ligand_atoms_from_pdb(
        pdb,
        known_ligand_resnames=["HOH"],
        excluded_hetero_resnames=["HOH"],
    )

    assert atoms == []


def test_missing_ligand_reports_null_with_reason(tmp_path: Path) -> None:
    manifest = _write_dataset(tmp_path, ligand_names=["MISS"])

    result = run_posthoc_validation(
        manifest_path=manifest,
        stage9h_results=tmp_path / "stage9h",
        output_root=tmp_path / "out",
    )

    target = result.target_results[0]
    assert target.ligand_atom_count == 0
    assert target.ligand_box_coverage.value is None
    assert target.ligand_box_coverage.reason == "known_ligand_atoms_not_found"


def test_known_site_residue_recall_calculation() -> None:
    metric = known_site_residue_recall(
        known_site_residues=["Lys85", "Asp133"],
        observed_residues={"LYS85", "Val110"},
    )

    assert metric.value == 0.5


def test_no_known_residues_reports_null() -> None:
    metric = known_site_residue_recall(
        known_site_residues=[],
        observed_residues={"Lys85"},
    )

    assert metric.value is None
    assert metric.reason == "known_site_residues_not_supplied"


def test_aggregate_means_ignore_nulls(tmp_path: Path) -> None:
    first = _write_target(tmp_path, "target-a", ligand_names=["LIG"], ligand_x=0.0)
    second = _write_target(tmp_path, "target-b", ligand_names=["MISS"], ligand_x=50.0)
    manifest = _write_manifest(tmp_path, [first, second])
    _write_stage9h_dirs(tmp_path, ["target-a", "target-b"])

    result = run_posthoc_validation(
        manifest_path=manifest,
        stage9h_results=tmp_path / "stage9h",
        output_root=tmp_path / "out",
    )

    assert result.summary.completed_target_count == 2
    assert result.summary.mean_ligand_box_coverage == 1.0


def test_no_production_ranking_or_policy_files_are_modified(tmp_path: Path) -> None:
    manifest = _write_dataset(tmp_path)
    policy_file = (
        tmp_path
        / "stage9h"
        / "targets"
        / "target-a"
        / "policy_results"
        / "candidate_policy_decisions.json"
    )
    before = policy_file.read_text(encoding="utf-8")

    run_posthoc_validation(
        manifest_path=manifest,
        stage9h_results=tmp_path / "stage9h",
        output_root=tmp_path / "out",
    )

    assert policy_file.read_text(encoding="utf-8") == before
    assert "ligand" not in before.lower()


def test_runner_writes_expected_outputs(tmp_path: Path) -> None:
    manifest = _write_dataset(tmp_path)

    result = run_posthoc_validation(
        manifest_path=manifest,
        stage9h_results=tmp_path / "stage9h",
        output_root=tmp_path / "out",
    )

    assert result.technical_success is True
    assert (tmp_path / "out" / "posthoc_validation_summary.json").exists()
    assert (tmp_path / "out" / "posthoc_validation_summary.md").exists()
    assert (tmp_path / "out" / "targets" / "target-a" / "posthoc_validation.json").exists()
    assert (tmp_path / "out" / "targets" / "target-a" / "posthoc_validation.md").exists()


def test_invalid_validation_mode_rejected(tmp_path: Path) -> None:
    manifest = _write_dataset(tmp_path, validation_mode="production")

    with pytest.raises(PosthocValidationError, match="posthoc metadata validation failed"):
        run_posthoc_validation(
            manifest_path=manifest,
            stage9h_results=tmp_path / "stage9h",
            output_root=tmp_path / "out",
        )


def _write_dataset(
    tmp_path: Path,
    *,
    ligand_names: list[str] | None = None,
    validation_mode: str = "post_hoc_only",
) -> Path:
    target = _write_target(
        tmp_path,
        "target-a",
        ligand_names=ligand_names or ["LIG"],
        ligand_x=0.0,
        validation_mode=validation_mode,
    )
    manifest = _write_manifest(tmp_path, [target])
    _write_stage9h_dirs(tmp_path, ["target-a"])
    return manifest


def _write_target(
    tmp_path: Path,
    target_id: str,
    *,
    ligand_names: list[str],
    ligand_x: float,
    validation_mode: str = "post_hoc_only",
) -> dict[str, str | bool]:
    root = tmp_path / "targets" / target_id
    (root / "structure").mkdir(parents=True)
    (root / "literature").mkdir()
    (root / "validation").mkdir()
    (root / "frozen" / "stage8").mkdir(parents=True)
    (root / "literature" / "article.pdf").write_bytes(b"%PDF-1.4\n")
    (root / "structure" / "structure.pdb").write_text(
        "\n".join(
            [
                _hetatm("C1", "LIG", "A", 1, ligand_x, 0.0, 0.0, "C"),
                _hetatm("O1", "HOH", "A", 2, 0.0, 0.0, 0.0, "O"),
            ]
        ),
        encoding="utf-8",
    )
    _write_json(
        root / "validation" / "posthoc_validation.json",
        {
            "target_id": target_id,
            "validation_mode": validation_mode,
            "known_pocket_label": "fixture pocket",
            "known_ligand_resnames": ligand_names,
            "excluded_hetero_resnames": ["HOH"],
            "known_site_residues": ["Lys85", "Asp133"],
            "provenance": {"fixture": True},
            "scientific_use": "retrospective_validation_only",
        },
    )
    _write_stage8(root / "frozen" / "stage8")
    return {
        "target_id": target_id,
        "target_name": f"Target {target_id}",
        "target_class": "fixture",
        "structure_path": f"targets/{target_id}/structure/structure.pdb",
        "article_path": f"targets/{target_id}/literature/article.pdf",
        "stage8_output_path": f"targets/{target_id}/frozen/stage8",
        "enabled": True,
    }


def _write_manifest(tmp_path: Path, targets: list[dict[str, str | bool]]) -> Path:
    path = tmp_path / "manifest.json"
    _write_json(
        path,
        {
            "benchmark_id": "posthoc-fixture",
            "targets": targets,
            "output_root": "results",
            "strict_target_mode": False,
            "continue_on_target_failure": True,
        },
    )
    return path


def _write_stage9h_dirs(tmp_path: Path, target_ids: list[str]) -> None:
    for target_id in target_ids:
        policy_dir = tmp_path / "stage9h" / "targets" / target_id / "policy_results"
        policy_dir.mkdir(parents=True)
        _write_json(policy_dir / "candidate_policy_decisions.json", {"candidate_id": "pocket1"})


def _write_stage8(stage8: Path) -> None:
    _write_json(
        stage8 / "stage8_metrics.json",
        {
            "technical_success": True,
            "selected_result_id": "pocket1",
            "selected_pocket_kind": "unmerged",
        },
    )
    _write_json(
        stage8 / "pipeline_state.json",
        {
            "match_results": [
                {
                    "contacts": [
                        {"residue": {"residue_name": "LYS", "residue_number": 85}},
                    ],
                    "fpocket_candidate": {
                        "candidate_id": "pocket1",
                        "alpha_spheres": [
                            {
                                "center": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "radius_angstrom": 2.0,
                            }
                        ],
                    },
                }
            ]
        },
    )
    _write_json(
        stage8 / "complete_report.json",
        {
            "grid_results": [
                {
                    "grid_id": "pocket1_grid",
                    "points": [
                        {
                            "coordinate": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "is_retained": True,
                        },
                        {
                            "coordinate": {"x": 1.5, "y": 0.0, "z": 0.0},
                            "is_retained": True,
                        },
                    ],
                }
            ]
        },
    )


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def _hetatm(
    atom: str,
    resname: str,
    chain: str,
    residue_number: int,
    x: float,
    y: float,
    z: float,
    element: str,
) -> str:
    return (
        f"HETATM{1:5d} {atom:<4} {resname:>3} {chain}{residue_number:4d}    "
        f"{x:8.3f}{y:8.3f}{z:8.3f}{1.00:6.2f}{20.00:6.2f}          {element:>2}"
    )
