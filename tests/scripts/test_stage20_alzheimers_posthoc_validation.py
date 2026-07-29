from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def test_stage20_cli_writes_expected_outputs(tmp_path: Path) -> None:
    _write_dataset(tmp_path)
    command = [
        sys.executable,
        "scripts/run_stage20_alzheimers_posthoc_validation.py",
        "--benchmark-root",
        str(tmp_path),
        "--stage19-dir",
        str(tmp_path / "results" / "stage19"),
        "--output-dir",
        str(tmp_path / "results" / "stage20"),
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert "Target count: 1" in completed.stdout
    assert "Preflight passed: 1" in completed.stdout
    assert (tmp_path / "results" / "stage20" / "posthoc_validation_summary.json").exists()


def test_stage20_cli_failure_exit_code(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "scripts/run_stage20_alzheimers_posthoc_validation.py",
        "--benchmark-root",
        str(tmp_path / "missing"),
        "--stage19-dir",
        str(tmp_path / "stage19"),
        "--output-dir",
        str(tmp_path / "out"),
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 1
    assert "Stage 20 failed:" in completed.stderr


def _write_dataset(tmp_path: Path) -> None:
    root = tmp_path / "targets" / "ache"
    (root / "metadata").mkdir(parents=True)
    (root / "structure").mkdir()
    (root / "validation").mkdir()
    (root / "stage8").mkdir()
    _write_json(
        tmp_path / "manifest.json",
        {
            "benchmark_name": "fixture",
            "benchmark_version": "test",
            "milestone": "Stage 17 \u2014 Alzheimer\u2019s Eight-Target Benchmark Framework",
            "benchmark_date": "2026-07-29",
            "target_count": 1,
            "target_ids": ["ache"],
            "policy_set": ["baseline_hard_threshold", "recall_driven", "mmef"],
            "data_scope": "readiness_metadata_only",
        },
    )
    _write_json(
        root / "metadata" / "target.json",
        {
            "target_id": "ache",
            "target_name": "Acetylcholinesterase",
            "gene_symbol": "ACHE",
            "protein_class": "enzyme",
            "uniprot_id": "P00000",
            "preferred_pdb": "TEST",
            "preferred_chain": "A",
            "preferred_ligand": "LIG",
            "expected_validation_type": "ligand",
            "structure_status": "available",
            "literature_status": "available",
            "stage8_status": "frozen",
            "benchmark_status": "ready_for_stage9",
        },
    )
    (root / "structure" / "structure.pdb").write_text(
        _hetatm("C1", "LIG", "A", 1, 0.0, 0.0, 0.0, "C"),
        encoding="utf-8",
    )
    _write_json(
        root / "validation" / "validation_reference.json",
        {
            "target_id": "ache",
            "validation_status": "prepared",
            "validation_mode": "post_hoc_only",
            "known_ligand_resnames": ["LIG"],
            "ligand_copies": [{"resname": "LIG", "chain_id": "A", "residue_number": 1}],
            "excluded_hetero_resnames": [],
            "known_site_residues": [],
            "scientific_use": "post_hoc_validation_only",
            "production_exclusion": "must_not_influence_matching_ranking_or_grid_generation",
        },
    )
    _write_json(
        tmp_path / "results" / "stage19" / "target_policy_summary.json",
        {
            "targets": [
                {
                    "target_id": "ache",
                    "stage8_usable": True,
                    "selected_result_id": "pocket1",
                }
            ]
        },
    )
    _write_json(
        root / "stage8" / "stage8_metrics.json",
        {"selected_result_id": "pocket1", "selected_pocket_kind": "unmerged"},
    )
    _write_json(
        root / "stage8" / "pipeline_state.json",
        {
            "match_results": [
                {
                    "contacts": [],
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
        root / "stage8" / "complete_report.json",
        {
            "grid_results": [
                {
                    "grid_id": "pocket1_grid",
                    "points": [
                        {"coordinate": {"x": 0.0, "y": 0.0, "z": 0.0}, "is_retained": True}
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
