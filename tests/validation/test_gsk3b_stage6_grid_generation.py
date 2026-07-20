import json
from pathlib import Path

import pytest

from pocket_platform.config import AppSettings, FileInputSettings, GridSettings
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet
from scripts.run_gsk3b_stage6_grid_generation import (
    Stage6ValidationError,
    run_stage6_gsk3b_grid_generation,
)


def test_stage6_top_unmerged_result_generates_grid_and_exports(tmp_path: Path) -> None:
    inputs = write_stage6_inputs(tmp_path / "inputs", top_kind="unmerged")
    report_dir = tmp_path / "stage6"

    result = run_stage6_gsk3b_grid_generation(
        structure_path=inputs["structure"],
        fpocket_candidates_path=inputs["candidates"],
        ranking_path=inputs["ranking"],
        ranking_table_path=inputs["ranking_table"],
        merged_pockets_path=inputs["merged"],
        report_directory=report_dir,
        settings=settings(tmp_path, hull=False, steric=False),
    )

    metrics = json.loads((report_dir / "stage6_metrics.json").read_text(encoding="utf-8"))
    docking_box = json.loads((report_dir / "docking_box.json").read_text(encoding="utf-8"))
    audit = json.loads((report_dir / "grid_generation_audit.json").read_text(encoding="utf-8"))
    selected = json.loads((report_dir / "selected_ranked_pocket.json").read_text(encoding="utf-8"))
    xyz = (report_dir / "selected_pocket_grid.xyz").read_text(encoding="utf-8")
    csv_text = (report_dir / "selected_pocket_grid.csv").read_text(encoding="utf-8")
    pdb_text = (report_dir / "selected_pocket_grid.pdb").read_text(encoding="utf-8")
    vina = (report_dir / "vina.conf").read_text(encoding="utf-8")
    summary = (report_dir / "stage6_summary.md").read_text(encoding="utf-8")

    assert result.stage_passed is True
    assert metrics["selected_result_id"] == "pocket_b"
    assert metrics["merged_status"] == "unmerged"
    assert metrics["source_candidate_ids"] == ["pocket_b"]
    assert metrics["score_label"] == "score_not_probability"
    assert metrics["final_grid_point_count"] > 0
    assert metrics["deterministic_output_checksum"]
    assert docking_box["final_grid_point_count"] == metrics["final_grid_point_count"]
    assert audit["final_grid_point_count"] == metrics["final_grid_point_count"]
    assert int(xyz.splitlines()[0]) == metrics["final_grid_point_count"]
    assert len(csv_text.splitlines()) - 1 == metrics["final_grid_point_count"]
    assert pdb_text.count("HETATM") == metrics["final_grid_point_count"]
    assert "center_x" in vina and "size_z" in vina
    assert selected["tie_or_ambiguity_state"] is False
    assert selected["source_reference"]["kind"] == "unmerged"
    assert selected["source_reference"]["source_component_ids"] == ["pocket_b"]
    assert "pocket1" not in summary
    assert str(tmp_path) not in summary


def test_stage6_top_merged_result_uses_union_components(tmp_path: Path) -> None:
    inputs = write_stage6_inputs(tmp_path / "inputs", top_kind="merged")
    report_dir = tmp_path / "stage6"

    result = run_stage6_gsk3b_grid_generation(
        structure_path=inputs["structure"],
        fpocket_candidates_path=inputs["candidates"],
        ranking_path=inputs["ranking"],
        ranking_table_path=inputs["ranking_table"],
        merged_pockets_path=inputs["merged"],
        report_directory=report_dir,
        settings=settings(tmp_path, hull=False, steric=False),
    )

    metrics = json.loads((report_dir / "stage6_metrics.json").read_text(encoding="utf-8"))
    selected = json.loads((report_dir / "selected_ranked_pocket.json").read_text(encoding="utf-8"))

    assert result.stage_passed is True
    assert metrics["selected_result_id"] == "merged_pocket_a_pocket_b"
    assert metrics["merged_status"] == "merged"
    assert metrics["source_candidate_ids"] == ["pocket_a", "pocket_b"]
    assert metrics["alpha_sphere_count"] == 2
    assert [item["candidate_id"] for item in selected["source_candidates"]] == [
        "pocket_a",
        "pocket_b",
    ]
    assert selected["source_reference"]["kind"] == "merged"
    assert selected["source_reference"]["selected_result_id"] == "merged_pocket_a_pocket_b"
    assert selected["source_reference"]["source_component_ids"] == ["pocket_a", "pocket_b"]


def test_stage6_tied_results_preserve_ambiguity_but_select_deterministically(
    tmp_path: Path,
) -> None:
    inputs = write_stage6_inputs(tmp_path / "inputs", top_kind="tie")
    report_dir = tmp_path / "stage6"

    run_stage6_gsk3b_grid_generation(
        structure_path=inputs["structure"],
        fpocket_candidates_path=inputs["candidates"],
        ranking_path=inputs["ranking"],
        ranking_table_path=inputs["ranking_table"],
        merged_pockets_path=inputs["merged"],
        report_directory=report_dir,
        settings=settings(tmp_path, hull=False, steric=False),
    )

    selected = json.loads((report_dir / "selected_ranked_pocket.json").read_text(encoding="utf-8"))
    metrics = json.loads((report_dir / "stage6_metrics.json").read_text(encoding="utf-8"))

    assert selected["tied_result_ids"] == ["pocket_a", "pocket_b"]
    assert selected["selected_result"]["result_id"] == "pocket_a"
    assert selected["tie_or_ambiguity_state"] is True
    assert metrics["equivalent_chain_ambiguity"] is True


def test_stage6_no_alpha_spheres_fails_explicitly(tmp_path: Path) -> None:
    inputs = write_stage6_inputs(tmp_path / "inputs", top_kind="unmerged", no_alpha=True)

    with pytest.raises(Stage6ValidationError) as error:
        run_stage6_gsk3b_grid_generation(
            structure_path=inputs["structure"],
            fpocket_candidates_path=inputs["candidates"],
            ranking_path=inputs["ranking"],
            ranking_table_path=inputs["ranking_table"],
            merged_pockets_path=inputs["merged"],
            report_directory=tmp_path / "stage6",
            settings=settings(tmp_path, hull=False, steric=False),
        )

    assert error.value.failure_kind == "no_alpha_spheres"


def test_stage6_replaces_stale_outputs(tmp_path: Path) -> None:
    inputs = write_stage6_inputs(tmp_path / "inputs", top_kind="unmerged")
    report_dir = tmp_path / "stage6"
    report_dir.mkdir()
    (report_dir / "stage6_summary.md").write_text("stale", encoding="utf-8")

    run_stage6_gsk3b_grid_generation(
        structure_path=inputs["structure"],
        fpocket_candidates_path=inputs["candidates"],
        ranking_path=inputs["ranking"],
        ranking_table_path=inputs["ranking_table"],
        merged_pockets_path=inputs["merged"],
        report_directory=report_dir,
        settings=settings(tmp_path, hull=False, steric=False),
    )

    assert "stale" not in (report_dir / "stage6_summary.md").read_text(encoding="utf-8")


def write_stage6_inputs(
    directory: Path,
    *,
    top_kind: str,
    no_alpha: bool = False,
) -> dict[str, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    structure = write_structure(directory / "6AE3.pdb")
    candidates = [
        candidate("pocket_a", x=5.0, chain_id="A", no_alpha=False),
        candidate("pocket_b", x=15.0, chain_id="B", no_alpha=no_alpha),
    ]
    candidates_path = directory / "fpocket_candidates.json"
    ranking_path = directory / "ranking.json"
    ranking_table_path = directory / "ranking_table.csv"
    merged_path = directory / "merged_pockets.json"
    candidates_path.write_text(
        json.dumps({"candidates": [item.model_dump(mode="json") for item in candidates]}),
        encoding="utf-8",
    )
    ranking = ranking_payload(top_kind)
    ranking_path.write_text(json.dumps(ranking), encoding="utf-8")
    ranking_table_path.write_text("result_id,ranking_score\n", encoding="utf-8")
    merged_path.write_text("[]\n", encoding="utf-8")
    return {
        "structure": structure,
        "candidates": candidates_path,
        "ranking": ranking_path,
        "ranking_table": ranking_table_path,
        "merged": merged_path,
    }


def ranking_payload(top_kind: str) -> list[dict[str, object]]:
    if top_kind == "merged":
        return [
            ranked("merged_pocket_a_pocket_b", "merged", ["pocket_a", "pocket_b"], 0.95),
            ranked("pocket_b", "unmerged", ["pocket_b"], 0.90),
        ]
    if top_kind == "tie":
        return [
            ranked("pocket_b", "unmerged", ["pocket_b"], 0.90),
            ranked("pocket_a", "unmerged", ["pocket_a"], 0.90),
        ]
    return [
        ranked("pocket_b", "unmerged", ["pocket_b"], 0.95),
        ranked("pocket_a", "unmerged", ["pocket_a"], 0.80),
    ]


def ranked(
    result_id: str,
    kind: str,
    components: list[str],
    score: float,
) -> dict[str, object]:
    return {
        "result_id": result_id,
        "pocket_kind": kind,
        "source_component_ids": components,
        "chains_represented": ["A", "B"] if len(components) > 1 else [components[0][-1].upper()],
        "ranking_score": score,
        "score_label": "score_not_probability",
    }


def candidate(
    candidate_id: str,
    *,
    x: float,
    chain_id: str,
    no_alpha: bool,
) -> FpocketCandidate:
    residue_number = 85 if chain_id == "A" else 133
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(
            score=1.0,
            druggability_score=0.8,
            volume=100.0,
            alpha_sphere_count=0 if no_alpha else 1,
            mean_alpha_sphere_radius=None if no_alpha else 2.0,
            descriptor_source_artifact_id="info",
        ),
        residues=[
            ResidueIdentity(
                chain_id=chain_id,
                residue_name="LYS" if chain_id == "A" else "ASP",
                residue_number=residue_number,
            )
        ],
        alpha_spheres=[]
        if no_alpha
        else [
            AlphaSphere(
                sphere_id=f"{candidate_id}:s1",
                center=AtomCoordinate(x=x, y=5.0, z=5.0),
                radius_angstrom=2.0,
            )
        ],
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
            artifact_type="fpocket_pocket_atoms",
            provenance="test",
        ),
    )


def write_structure(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["HEADER    STAGE6 TEST STRUCTURE"]
    serial = 1
    for chain_id, residue_name, residue_number, x in [
        ("A", "LYS", 85, 5.0),
        ("B", "ASP", 133, 15.0),
    ]:
        for atom_name, dx, dy, dz in [
            ("N", -1.0, -1.0, -1.0),
            ("CA", 1.0, -1.0, 1.0),
            ("C", -1.0, 1.0, 1.0),
            ("O", 1.0, 1.0, -1.0),
        ]:
            lines.append(
                atom_line(
                    serial=serial,
                    atom_name=atom_name,
                    residue_name=residue_name,
                    chain_id=chain_id,
                    residue_number=residue_number,
                    x=x + dx,
                    y=5.0 + dy,
                    z=5.0 + dz,
                )
            )
            serial += 1
        lines.append("TER")
    lines.append("END")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def atom_line(
    *,
    serial: int,
    atom_name: str,
    residue_name: str,
    chain_id: str,
    residue_number: int,
    x: float,
    y: float,
    z: float,
) -> str:
    element = atom_name[0]
    return (
        f"ATOM  {serial:5d} {atom_name:^4s} {residue_name:>3s} {chain_id}"
        f"{residue_number:4d}    "
        f"{x:8.3f}{y:8.3f}{z:8.3f}{1.0:6.2f}{20.0:6.2f}          "
        f"{element:>2s}"
    )


def settings(tmp_path: Path, *, hull: bool, steric: bool) -> AppSettings:
    return AppSettings(
        file_inputs=FileInputSettings(
            maximum_structure_size_mb=2,
            job_root_directory=tmp_path / "jobs",
        ),
        grid=GridSettings(
            grid_spacing_angstrom=1.0,
            convex_hull_enabled=hull,
            van_der_waals_clash_filtering_enabled=steric,
            clash_tolerance_angstrom=0.0,
            maximum_grid_points=10_000,
        ),
    )
