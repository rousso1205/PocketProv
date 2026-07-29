from __future__ import annotations

import json
from pathlib import Path

import pytest

from pocket_platform.evaluation.alzheimers_benchmark_readiness import load_target_metadata
from pocket_platform.evaluation.alzheimers_posthoc_validation import (
    AlzheimerPosthocValidationError,
    preflight_validation_reference,
    run_alzheimers_posthoc_validation,
)


def test_preflight_passes_for_configured_ligand_copy(tmp_path: Path) -> None:
    root = _write_target(tmp_path, "ache", stage8_usable=True)
    metadata = load_target_metadata(root / "metadata" / "target.json")

    reference, preflight, atoms = preflight_validation_reference(
        target_root=root,
        metadata=metadata,
    )

    assert reference.target_id == "ache"
    assert preflight.status == "pass"
    assert preflight.found_ligand_copies[0].resname == "LIG"
    assert len(atoms) == 2


def test_preflight_fails_for_missing_ligand_copy(tmp_path: Path) -> None:
    root = _write_target(tmp_path, "ache", stage8_usable=True)
    _write_json(
        root / "validation" / "validation_reference.json",
        _validation_reference("ache", residue_number=999),
    )
    metadata = load_target_metadata(root / "metadata" / "target.json")

    _, preflight, atoms = preflight_validation_reference(target_root=root, metadata=metadata)

    assert preflight.status == "fail"
    assert preflight.errors == ["missing_ligand_copy:LIG:A:999"]
    assert atoms == []


def test_run_writes_outputs_and_evaluates_usable_targets(tmp_path: Path) -> None:
    _write_dataset(tmp_path, [("ache", True), ("hdac2", False)])

    result = run_alzheimers_posthoc_validation(
        benchmark_root=tmp_path,
        stage19_dir=tmp_path / "results" / "stage19",
        output_dir=tmp_path / "results" / "stage20",
    )

    assert result.technical_success is True
    assert result.summary.target_count == 2
    assert result.summary.evaluated_target_count == 1
    assert result.summary.prepared_but_not_evaluable_count == 1
    assert result.summary.targets_with_ligand_atoms == 2
    assert result.target_results[0].ligand_atom_count > 0
    assert (tmp_path / "results" / "stage20" / "posthoc_validation_summary.json").exists()
    assert (
        tmp_path / "results" / "stage20" / "targets" / "ache" / "posthoc_validation.md"
    ).exists()


def test_missing_grid_reports_null_reason(tmp_path: Path) -> None:
    _write_dataset(tmp_path, [("ache", True)], include_grid=False)

    result = run_alzheimers_posthoc_validation(
        benchmark_root=tmp_path,
        stage19_dir=tmp_path / "results" / "stage19",
        output_dir=tmp_path / "results" / "stage20",
    )

    target = result.target_results[0]
    assert target.ligand_box_coverage.value is None
    assert target.ligand_box_coverage.reason == "selected_grid_points_unavailable"


def test_known_site_recall_uses_frozen_contacts(tmp_path: Path) -> None:
    _write_dataset(tmp_path, [("ache", True)])

    result = run_alzheimers_posthoc_validation(
        benchmark_root=tmp_path,
        stage19_dir=tmp_path / "results" / "stage19",
        output_dir=tmp_path / "results" / "stage20",
    )

    assert result.target_results[0].known_site_residue_recall.value == 0.5


def test_invalid_reference_type_rejected(tmp_path: Path) -> None:
    root = _write_target(tmp_path, "ache", stage8_usable=True)
    payload = _validation_reference("ache")
    payload["reference_type"] = "production_ligand"
    _write_json(root / "validation" / "validation_reference.json", payload)
    _write_manifest(tmp_path, ["ache"])
    _write_stage19(tmp_path, {"ache": True})

    with pytest.raises(AlzheimerPosthocValidationError, match="unsupported"):
        run_alzheimers_posthoc_validation(
            benchmark_root=tmp_path,
            stage19_dir=tmp_path / "results" / "stage19",
            output_dir=tmp_path / "results" / "stage20",
        )


def test_stage19_outputs_are_not_modified(tmp_path: Path) -> None:
    _write_dataset(tmp_path, [("ache", True)])
    stage19_file = tmp_path / "results" / "stage19" / "target_policy_summary.json"
    before = stage19_file.read_text(encoding="utf-8")

    run_alzheimers_posthoc_validation(
        benchmark_root=tmp_path,
        stage19_dir=tmp_path / "results" / "stage19",
        output_dir=tmp_path / "results" / "stage20",
    )

    assert stage19_file.read_text(encoding="utf-8") == before


def _write_dataset(
    tmp_path: Path,
    targets: list[tuple[str, bool]],
    *,
    include_grid: bool = True,
) -> None:
    target_ids = []
    stage19 = {}
    for target_id, usable in targets:
        _write_target(tmp_path, target_id, stage8_usable=usable, include_grid=include_grid)
        target_ids.append(target_id)
        stage19[target_id] = usable
    _write_manifest(tmp_path, target_ids)
    _write_stage19(tmp_path, stage19)


def _write_target(
    tmp_path: Path,
    target_id: str,
    *,
    stage8_usable: bool,
    include_grid: bool = True,
) -> Path:
    root = tmp_path / "targets" / target_id
    (root / "metadata").mkdir(parents=True)
    (root / "structure").mkdir()
    (root / "validation").mkdir()
    (root / "stage8").mkdir()
    _write_json(
        root / "metadata" / "target.json",
        {
            "target_id": target_id,
            "target_name": f"Target {target_id}",
            "gene_symbol": target_id.upper(),
            "protein_class": "fixture",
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
        "\n".join(
            [
                _hetatm("C1", "LIG", "A", 1, 0.0, 0.0, 0.0, "C"),
                _hetatm("O1", "LIG", "A", 1, 1.0, 0.0, 0.0, "O"),
                _hetatm("O1", "HOH", "A", 2, 0.0, 0.0, 0.0, "O"),
            ]
        ),
        encoding="utf-8",
    )
    status = "prepared" if stage8_usable else "prepared_but_not_evaluable"
    _write_json(
        root / "validation" / "validation_reference.json",
        _validation_reference(target_id, status=status),
    )
    _write_stage8(root / "stage8", include_grid=include_grid)
    return root


def _validation_reference(
    target_id: str,
    *,
    status: str = "prepared",
    residue_number: int = 1,
) -> dict[str, object]:
    return {
        "target_id": target_id,
        "validation_status": status,
        "validation_mode": "post_hoc_only",
        "reference_type": "ligand_and_residue_set",
        "known_ligand_resnames": ["LIG"],
        "ligand_copies": [{"resname": "LIG", "chain_id": "A", "residue_number": residue_number}],
        "excluded_hetero_resnames": ["HOH"],
        "known_site_residues": ["Lys85", "Asp133"],
        "scientific_use": "post_hoc_validation_only",
        "production_exclusion": "must_not_influence_matching_ranking_or_grid_generation",
    }


def _write_manifest(tmp_path: Path, target_ids: list[str]) -> None:
    _write_json(
        tmp_path / "manifest.json",
        {
            "benchmark_name": "fixture-alzheimers",
            "benchmark_version": "test",
            "milestone": "Stage 17 \u2014 Alzheimer\u2019s Eight-Target Benchmark Framework",
            "benchmark_date": "2026-07-29",
            "target_count": len(target_ids),
            "target_ids": sorted(target_ids),
            "policy_set": ["baseline_hard_threshold", "recall_driven", "mmef"],
            "data_scope": "readiness_metadata_only",
        },
    )


def _write_stage19(tmp_path: Path, usable_by_target: dict[str, bool]) -> None:
    _write_json(
        tmp_path / "results" / "stage19" / "target_policy_summary.json",
        {
            "targets": [
                {
                    "target_id": target_id,
                    "stage8_usable": usable,
                    "selected_result_id": "pocket1" if usable else None,
                }
                for target_id, usable in sorted(usable_by_target.items())
            ]
        },
    )


def _write_stage8(stage8: Path, *, include_grid: bool = True) -> None:
    _write_json(
        stage8 / "stage8_metrics.json",
        {"selected_result_id": "pocket1", "selected_pocket_kind": "unmerged"},
    )
    _write_json(
        stage8 / "pipeline_state.json",
        {
            "match_results": [
                {
                    "contacts": [{"residue": {"residue_name": "LYS", "residue_number": 85}}],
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
    report = {"grid_results": []}
    if include_grid:
        report["grid_results"].append(
            {
                "grid_id": "pocket1_grid",
                "points": [
                    {"coordinate": {"x": 0.0, "y": 0.0, "z": 0.0}, "is_retained": True},
                    {"coordinate": {"x": 1.5, "y": 0.0, "z": 0.0}, "is_retained": True},
                ],
            }
        )
    _write_json(stage8 / "complete_report.json", report)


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
