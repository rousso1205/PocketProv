from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def test_stage9i_cli_writes_expected_files(tmp_path: Path) -> None:
    manifest = _write_dataset(tmp_path)
    command = [
        sys.executable,
        "scripts/run_stage9i_posthoc_validation.py",
        "--manifest",
        str(manifest),
        "--stage9h-results",
        str(tmp_path / "stage9h"),
        "--output-root",
        str(tmp_path / "out"),
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 0
    assert "Target count: 1" in completed.stdout
    assert (tmp_path / "out" / "posthoc_validation_summary.json").exists()
    assert (tmp_path / "out" / "targets" / "target-cli" / "posthoc_validation.md").exists()


def test_stage9i_cli_failure_exit_code(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "scripts/run_stage9i_posthoc_validation.py",
        "--manifest",
        str(tmp_path / "missing.json"),
        "--stage9h-results",
        str(tmp_path / "stage9h"),
        "--output-root",
        str(tmp_path / "out"),
    ]

    completed = subprocess.run(command, capture_output=True, text=True, shell=False)

    assert completed.returncode == 1
    assert "Stage 9i failed:" in completed.stdout


def _write_dataset(tmp_path: Path) -> Path:
    root = tmp_path / "targets" / "target-cli"
    (root / "structure").mkdir(parents=True)
    (root / "literature").mkdir()
    (root / "validation").mkdir()
    (root / "frozen" / "stage8").mkdir(parents=True)
    (root / "literature" / "article.pdf").write_bytes(b"%PDF-1.4\n")
    (root / "structure" / "structure.pdb").write_text(
        _hetatm("C1", "LIG", "A", 1, 0.0, 0.0, 0.0, "C"),
        encoding="utf-8",
    )
    _write_json(
        root / "validation" / "posthoc_validation.json",
        {
            "target_id": "target-cli",
            "validation_mode": "post_hoc_only",
            "known_ligand_resnames": ["LIG"],
            "excluded_hetero_resnames": [],
            "known_site_residues": [],
            "scientific_use": "retrospective_validation_only",
        },
    )
    _write_json(
        root / "frozen" / "stage8" / "stage8_metrics.json",
        {
            "technical_success": True,
            "selected_result_id": "pocket1",
            "selected_pocket_kind": "unmerged",
        },
    )
    _write_json(
        root / "frozen" / "stage8" / "pipeline_state.json",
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
        root / "frozen" / "stage8" / "complete_report.json",
        {
            "grid_results": [
                {
                    "grid_id": "pocket1_grid",
                    "points": [
                        {
                            "coordinate": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "is_retained": True,
                        }
                    ],
                }
            ]
        },
    )
    (tmp_path / "stage9h" / "targets" / "target-cli" / "policy_results").mkdir(
        parents=True
    )
    manifest = tmp_path / "manifest.json"
    _write_json(
        manifest,
        {
            "benchmark_id": "cli",
            "targets": [
                {
                    "target_id": "target-cli",
                    "target_name": "Target CLI",
                    "target_class": "fixture",
                    "structure_path": "targets/target-cli/structure/structure.pdb",
                    "article_path": "targets/target-cli/literature/article.pdf",
                    "stage8_output_path": "targets/target-cli/frozen/stage8",
                    "enabled": True,
                }
            ],
        },
    )
    return manifest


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
