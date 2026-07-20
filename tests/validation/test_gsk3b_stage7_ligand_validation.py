import json
from hashlib import sha256
from pathlib import Path

import pytest

from scripts.run_gsk3b_stage7_ligand_validation import (
    RETROSPECTIVE_STATEMENT,
    Stage7ValidationError,
    run_stage7_gsk3b_ligand_validation,
)


def test_stage7_retrospective_ligand_validation_passes_with_frozen_outputs(
    tmp_path: Path,
) -> None:
    inputs = write_stage7_inputs(tmp_path / "inputs")
    report_dir = tmp_path / "stage7"

    result = run_stage7_gsk3b_ligand_validation(
        structure_path=inputs["structure"],
        ranking_path=inputs["ranking"],
        selected_pocket_path=inputs["selected"],
        grid_audit_path=inputs["grid_audit"],
        docking_box_path=inputs["box"],
        grid_csv_path=inputs["grid"],
        report_directory=report_dir,
        expected_ligand_residue_name="MRI",
    )

    metrics = json.loads((report_dir / "stage7_metrics.json").read_text(encoding="utf-8"))
    inventory = json.loads(
        (report_dir / "ligand_candidate_inventory.json").read_text(encoding="utf-8")
    )
    box = json.loads((report_dir / "ligand_box_overlap.json").read_text(encoding="utf-8"))
    grid = json.loads((report_dir / "ligand_grid_overlap.json").read_text(encoding="utf-8"))
    alpha = json.loads(
        (report_dir / "ligand_alpha_sphere_overlap.json").read_text(encoding="utf-8")
    )
    pairings = json.loads((report_dir / "ligand_copy_pairings.json").read_text(encoding="utf-8"))
    frozen_manifest = json.loads(
        (report_dir / "frozen_input_manifest.json").read_text(encoding="utf-8")
    )
    summary = (report_dir / "stage7_summary.md").read_text(encoding="utf-8")

    assert result.stage_passed is True
    assert metrics["selected_frozen_pocket_id"] == "pocket_a"
    assert metrics["score_label"] == "score_not_probability"
    assert metrics["ligand_residue_name"] == "MRI"
    assert metrics["ligand_copy_count"] == 2
    assert metrics["equivalent_copy_ambiguity"] is True
    assert metrics["heavy_atom_box_coverage"] == 1.0
    assert metrics["grid_coverage_by_threshold"]["3.0"] == 1.0
    assert metrics["alpha_sphere_coverage"] == 1.0
    assert box["overall_fraction_inside_box"] == 1.0
    assert grid["maximum_nearest_grid_distance"] <= 1.0
    assert alpha["ligand_heavy_atom_alpha_sphere_coverage"] == 1.0
    assert len(pairings) == 4
    assert any(item["classification_reason"] == "water_excluded" for item in inventory)
    assert any(item["classification_reason"] == "common_ion_excluded" for item in inventory)
    assert any(
        item["classification_reason"] == "protein_modification_excluded" for item in inventory
    )
    assert any(
        item["classification_reason"] == "buffer_or_crystallization_additive_excluded"
        for item in inventory
    )
    assert RETROSPECTIVE_STATEMENT in summary
    assert str(tmp_path) not in summary
    assert all(not Path(item["path"]).is_absolute() for item in frozen_manifest)


def test_stage7_equivalent_ligand_copies_are_evaluated_independently(
    tmp_path: Path,
) -> None:
    inputs = write_stage7_inputs(
        tmp_path / "inputs",
        ligand_offsets_by_chain={"A": 20.0, "B": 0.0},
    )
    frozen_stage6_checksums = {
        name: sha256(path.read_bytes()).hexdigest()
        for name, path in inputs.items()
        if name in {"ranking", "selected", "grid_audit", "box", "grid"}
    }
    report_dir = tmp_path / "stage7"

    result = run_stage7_gsk3b_ligand_validation(
        structure_path=inputs["structure"],
        ranking_path=inputs["ranking"],
        selected_pocket_path=inputs["selected"],
        grid_audit_path=inputs["grid_audit"],
        docking_box_path=inputs["box"],
        grid_csv_path=inputs["grid"],
        report_directory=report_dir,
        expected_ligand_residue_name="MRI",
    )

    copy_metrics = json.loads((report_dir / "ligand_copy_metrics.json").read_text())
    pooled = json.loads((report_dir / "pooled_metrics.json").read_text())
    validation = json.loads((report_dir / "corresponding_copy_validation.json").read_text())
    pairings = json.loads((report_dir / "ligand_copy_pairings.json").read_text())
    metrics = json.loads((report_dir / "stage7_metrics.json").read_text())
    summary = (report_dir / "stage7_summary.md").read_text(encoding="utf-8")

    assert result.stage_passed is True
    assert copy_metrics["A:MRI:401"]["heavy_atom_count"] == 22
    assert copy_metrics["B:MRI:401"]["heavy_atom_count"] == 22
    assert copy_metrics["A:MRI:401"]["heavy_atom_box_coverage"] == 0.0
    assert copy_metrics["B:MRI:401"]["heavy_atom_box_coverage"] == 1.0
    assert copy_metrics["B:MRI:401"]["grid_coverage_by_threshold"]["3.0"] == 1.0
    assert copy_metrics["B:MRI:401"]["alpha_sphere_coverage"] == 1.0
    assert pooled["label"] == "pooled_across_equivalent_copies_not_used_for_pass"
    assert pooled["heavy_atom_box_coverage"] == 0.5
    assert pooled["grid_coverage_by_threshold"]["3.0"] == 0.5
    assert pooled["alpha_sphere_coverage"] == 0.5
    assert validation["pooled_metrics_used_for_pass"] is False
    assert validation["corresponding_copy_count"] == 2
    assert validation["validated_corresponding_copy_count"] == 1
    assert validation["stage7_scientific_validation_passed"] is True
    assert metrics["validated_corresponding_copy_count"] == 1
    assert len(pairings) == 4
    assert {pairing["classification"] for pairing in pairings} == {
        "corresponding",
        "non_corresponding_equivalent_copy",
    }
    assert (
        "Equivalent crystallographic ligand copies were evaluated independently."
        in summary
    )
    assert "Pooled metrics were not used for scientific pass/fail." in summary
    assert all(
        sha256(inputs[name].read_bytes()).hexdigest() == expected
        for name, expected in frozen_stage6_checksums.items()
    )


def test_stage7_missing_ligand_fails_explicitly(tmp_path: Path) -> None:
    inputs = write_stage7_inputs(tmp_path / "inputs", ligand_name="ABC")

    with pytest.raises(Stage7ValidationError) as error:
        run_stage7_gsk3b_ligand_validation(
            structure_path=inputs["structure"],
            ranking_path=inputs["ranking"],
            selected_pocket_path=inputs["selected"],
            grid_audit_path=inputs["grid_audit"],
            docking_box_path=inputs["box"],
            grid_csv_path=inputs["grid"],
            report_directory=tmp_path / "stage7",
            expected_ligand_residue_name="MRI",
        )

    assert error.value.failure_kind == "ligand_not_found"


def test_stage7_scientific_failure_below_overlap_thresholds(tmp_path: Path) -> None:
    inputs = write_stage7_inputs(tmp_path / "inputs", ligand_offset=20.0)
    report_dir = tmp_path / "stage7"

    result = run_stage7_gsk3b_ligand_validation(
        structure_path=inputs["structure"],
        ranking_path=inputs["ranking"],
        selected_pocket_path=inputs["selected"],
        grid_audit_path=inputs["grid_audit"],
        docking_box_path=inputs["box"],
        grid_csv_path=inputs["grid"],
        report_directory=report_dir,
        expected_ligand_residue_name="MRI",
    )

    metrics = json.loads((report_dir / "stage7_metrics.json").read_text(encoding="utf-8"))

    assert result.stage_passed is False
    assert "ligand_centroid_outside_box" in metrics["failed_checks"]
    assert "ligand_box_coverage_below_0.90" in metrics["failed_checks"]
    assert "ligand_grid_coverage_3.0_below_0.80" in metrics["failed_checks"]


def test_stage7_replaces_stale_outputs(tmp_path: Path) -> None:
    inputs = write_stage7_inputs(tmp_path / "inputs")
    report_dir = tmp_path / "stage7"
    report_dir.mkdir()
    (report_dir / "stage7_summary.md").write_text("stale", encoding="utf-8")

    run_stage7_gsk3b_ligand_validation(
        structure_path=inputs["structure"],
        ranking_path=inputs["ranking"],
        selected_pocket_path=inputs["selected"],
        grid_audit_path=inputs["grid_audit"],
        docking_box_path=inputs["box"],
        grid_csv_path=inputs["grid"],
        report_directory=report_dir,
        expected_ligand_residue_name="MRI",
    )

    assert "stale" not in (report_dir / "stage7_summary.md").read_text(encoding="utf-8")


def write_stage7_inputs(
    directory: Path,
    *,
    ligand_name: str = "MRI",
    ligand_offset: float = 0.0,
    ligand_offsets_by_chain: dict[str, float] | None = None,
) -> dict[str, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    structure = write_structure(
        directory / "6AE3.pdb",
        ligand_name,
        ligand_offset,
        ligand_offsets_by_chain,
    )
    ranking = directory / "ranking.json"
    selected = directory / "selected_ranked_pocket.json"
    grid_audit = directory / "grid_generation_audit.json"
    box = directory / "docking_box.json"
    grid = directory / "selected_pocket_grid.csv"
    ranking.write_text(json.dumps([{"result_id": "pocket_a"}]), encoding="utf-8")
    selected.write_text(json.dumps(selected_payload()), encoding="utf-8")
    grid_audit.write_text(json.dumps({"checksum": "frozen-grid-checksum"}), encoding="utf-8")
    box.write_text(json.dumps(docking_box()), encoding="utf-8")
    grid.write_text(grid_csv(), encoding="utf-8")
    return {
        "structure": structure,
        "ranking": ranking,
        "selected": selected,
        "grid_audit": grid_audit,
        "box": box,
        "grid": grid,
    }


def selected_payload() -> dict[str, object]:
    return {
        "selected_result": {
            "result_id": "pocket_a",
            "ranking_score": 0.9,
            "score_label": "score_not_probability",
            "chains_represented": ["A", "B"],
            "source_component_ids": ["pocket_a"],
            "pocket_kind": "unmerged",
        },
        "source_candidates": [
            {
                "candidate_id": "pocket_a",
                "descriptors": {
                    "descriptor_source_artifact_id": "info",
                    "score_label": "score_not_probability",
                },
                "residues": [
                    {
                        "chain_id": "A",
                        "residue_name": "LYS",
                        "residue_number": 85,
                        "is_standard_amino_acid": True,
                    }
                ],
                "alpha_spheres": [
                    {
                        "sphere_id": "pocket_a:s1",
                        "center": {"x": 5.0, "y": 5.0, "z": 5.0},
                        "radius_angstrom": 3.0,
                    }
                ],
                "pocket_atom_file": {
                    "path": "fpocket/pocket_a_atm.pdb",
                    "artifact_type": "fpocket_pocket_atoms",
                    "provenance": "test",
                },
            }
        ],
    }


def docking_box() -> dict[str, object]:
    return {
        "center_x": 5.0,
        "center_y": 5.0,
        "center_z": 5.0,
        "size_x": 8.0,
        "size_y": 8.0,
        "size_z": 8.0,
        "min_x": 1.0,
        "min_y": 1.0,
        "min_z": 1.0,
        "max_x": 9.0,
        "max_y": 9.0,
        "max_z": 9.0,
        "grid_spacing_angstrom": 1.0,
        "final_grid_point_count": 3,
    }


def grid_csv() -> str:
    return "\n".join(
        [
            "point_id,x,y,z,source_alpha_sphere_id",
            "1,5.000000,5.000000,5.000000,s1",
            "2,6.000000,5.000000,5.000000,s1",
            "3,5.000000,6.000000,5.000000,s1",
        ]
    ) + "\n"


def write_structure(
    path: Path,
    ligand_name: str,
    ligand_offset: float,
    ligand_offsets_by_chain: dict[str, float] | None,
) -> Path:
    lines = ["HEADER    STAGE7 TEST STRUCTURE"]
    serial = 1
    for atom_name, x, y, z in [
        ("N", 4.0, 4.0, 4.0),
        ("CA", 6.0, 4.0, 4.0),
        ("C", 4.0, 6.0, 4.0),
        ("O", 4.0, 4.0, 6.0),
    ]:
        lines.append(atom_line("ATOM", serial, atom_name, "LYS", "A", 85, x, y, z, atom_name[0]))
        serial += 1
    for chain_id in ["A", "B"]:
        offset = (
            ligand_offsets_by_chain.get(chain_id, ligand_offset)
            if ligand_offsets_by_chain is not None
            else ligand_offset
        )
        for index in range(22):
            atom_name = f"C{index + 1}"
            lines.append(
                atom_line(
                    "HETATM",
                    serial,
                    atom_name,
                    ligand_name,
                    chain_id,
                    401,
                    5.0 + (index % 3) * 0.2 + offset,
                    5.0 + ((index // 3) % 3) * 0.2 + offset,
                    5.0 + ((index // 9) % 3) * 0.2,
                    "C",
                )
            )
            serial += 1
    lines.extend(
        [
            atom_line("HETATM", serial, "O", "HOH", "A", 501, 0.0, 0.0, 0.0, "O"),
            atom_line("HETATM", serial + 1, "NA", "NA", "A", 502, 0.0, 0.0, 0.0, "NA"),
            atom_line("HETATM", serial + 2, "CA", "PTR", "A", 216, 0.0, 0.0, 0.0, "C"),
            atom_line("HETATM", serial + 3, "C1", "GOL", "A", 601, 0.0, 0.0, 0.0, "C"),
            "END",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def atom_line(
    record: str,
    serial: int,
    atom_name: str,
    residue_name: str,
    chain_id: str,
    residue_number: int,
    x: float,
    y: float,
    z: float,
    element: str,
) -> str:
    return (
        f"{record:<6}{serial:5d} {atom_name:^4s} {residue_name:>3s} {chain_id}"
        f"{residue_number:4d}    "
        f"{x:8.3f}{y:8.3f}{z:8.3f}{1.0:6.2f}{20.0:6.2f}          "
        f"{element:>2s}"
    )
