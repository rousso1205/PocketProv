from __future__ import annotations

import csv
import json
from pathlib import Path

from pocket_platform.config import AppSettings, GridSettings
from pocket_platform.grid.generator import GridBoundingBox, GridGenerationAudit
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact
from pocket_platform.schemas.grid import GridGenerationResult, GridPoint, GridSpecification
from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_fpocket import (
    PocketResidueExport,
    PublicationFpocketCandidate,
)
from pocket_platform.validation.case_study_grid import run_case_study_grid_generation
from pocket_platform.validation.case_study_matching import (
    EvidenceGeometryMetric,
    EvidenceSubgroupMetric,
)
from pocket_platform.validation.case_study_ranking import RankingSummary


def test_step9_selected_pocket_is_only_selection_source(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_ranking(tmp_path, selected="pocket2", max_recall="pocket1", max_jaccard="pocket1")
    _write_candidates(tmp_path, [_candidate("pocket1"), _candidate("pocket2")])
    _write_metric(tmp_path, [_metric("pocket1", recall=1.0), _metric("pocket2", recall=0.25)])
    _write_alpha_spheres(tmp_path, "pocket1", center_x=10.0)
    _write_alpha_spheres(tmp_path, "pocket2", center_x=0.0)

    result = run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.selected_pocket_id == "pocket2"
    assert result.summary.source_selection_step == "production_ranking_step9"
    assert result.summary.grid_center is not None
    assert result.summary.grid_center.x == 0.0


def test_grid_point_count_center_dimensions_and_spacing(tmp_path: Path) -> None:
    config_path = _write_basic_inputs(tmp_path)

    result = run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.final_grid_point_count == 7
    assert result.summary.grid_center is not None
    assert result.summary.grid_dimensions is not None
    assert result.summary.grid_center.model_dump() == {"x": 0.0, "y": 0.0, "z": 0.0}
    assert result.summary.grid_dimensions.model_dump() == {"x": 2.0, "y": 2.0, "z": 2.0}
    assert result.summary.grid_spacing == 1.0
    assert result.summary.source_alpha_sphere_count == 1
    assert result.summary.source_pocket_residue_count == 1


def test_grid_pdb_export_is_syntactically_valid(tmp_path: Path) -> None:
    config_path = _write_basic_inputs(tmp_path)

    run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    text = (tmp_path / "case" / "grid" / "grid_points.pdb").read_text(encoding="utf-8")
    assert text.startswith("HETATM")
    assert text.endswith("END\n")
    assert all(line.startswith("HETATM") or line == "END" for line in text.splitlines())


def test_grid_point_ordering_is_deterministic(tmp_path: Path) -> None:
    config_path = _write_basic_inputs(tmp_path)

    run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    rows = list(
        csv.DictReader(
            (tmp_path / "case" / "grid" / "grid_points.csv")
            .read_text(encoding="utf-8")
            .splitlines()
        )
    )
    coordinates = [(float(row["x"]), float(row["y"]), float(row["z"])) for row in rows]
    assert coordinates == sorted(coordinates)


def test_docking_box_is_derived_from_grid_not_ligand(tmp_path: Path) -> None:
    config_path = _write_basic_inputs(tmp_path)
    validation = tmp_path / "case" / "validation"
    validation.mkdir()
    (validation / "validation_reference.json").write_text(
        json.dumps({"known_ligand_center": [999.0, 999.0, 999.0]}),
        encoding="utf-8",
    )

    result = run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.docking_box is not None
    assert result.docking_box.center_x == 0.0
    assert result.docking_box.size_x == 2.0


def test_inherited_evidence_metrics_are_not_recomputed(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_ranking(tmp_path, selected="pocket1")
    _write_candidates(tmp_path, [_candidate("pocket1")])
    _write_metric(tmp_path, [_metric("pocket1", recall=0.123, precision=0.456, jaccard=0.078)])
    _write_alpha_spheres(tmp_path, "pocket1", center_x=0.0)

    result = run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.selected_pocket_evidence_recall == 0.123
    assert result.summary.selected_pocket_precision == 0.456
    assert result.summary.selected_pocket_jaccard == 0.078
    assert result.summary.evidence_metrics_source == "inherited_from_step8_not_recomputed"


def test_ranking_score_label_is_preserved(tmp_path: Path) -> None:
    config_path = _write_basic_inputs(tmp_path)

    result = run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.ranking_score_label == "score_not_probability"
    assert result.summary.selected_pocket_production_ranking_score == 0.8


def test_relative_paths_only_and_no_validation_reference_access(tmp_path: Path) -> None:
    frozen_summary = Path("data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_summary.md")
    before = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    config_path = _write_basic_inputs(tmp_path)
    validation = tmp_path / "case" / "validation"
    validation.mkdir()
    (validation / "validation_reference.json").write_text(
        json.dumps({"known_ligand_resnames": ["LIG"]}),
        encoding="utf-8",
    )

    run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    output = (tmp_path / "case" / "grid" / "grid_summary.json").read_text(encoding="utf-8")
    assert str(tmp_path).replace("\\", "/") not in output.replace("\\", "/")
    assert "known_ligand_resnames" not in output
    after = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    assert after == before


def test_scientific_isolation_reference_file_does_not_change_grid(tmp_path: Path) -> None:
    config_path = _write_basic_inputs(tmp_path)
    first = run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )
    validation = tmp_path / "case" / "validation"
    validation.mkdir()
    (validation / "validation_reference.json").write_text(
        json.dumps({"known_ligand_center": [500.0, 500.0, 500.0]}),
        encoding="utf-8",
    )
    second = run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
        overwrite=True,
    )

    assert second.summary.selected_pocket_id == first.summary.selected_pocket_id
    assert second.summary.grid_center == first.summary.grid_center
    assert second.summary.grid_dimensions == first.summary.grid_dimensions
    assert [p.coordinate for p in second.grid.points] == [p.coordinate for p in first.grid.points]


def test_production_grid_generator_is_reused(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import pocket_platform.validation.case_study_grid as module

    calls: list[str] = []

    def fake_generate_pocket_grid(**kwargs):  # type: ignore[no-untyped-def]
        calls.append(kwargs["source_pocket"].selected_result_id)
        grid = GridGenerationResult(
            grid_id="fake",
            specification=GridSpecification(spacing_angstrom=1.0),
            source_pocket=kwargs["source_pocket"],
            points=[
                GridPoint(
                    coordinate=AtomCoordinate(x=1.0, y=2.0, z=3.0, atom_name="GP"),
                    source_alpha_sphere_id="s1",
                )
            ],
            grid_artifact=FileArtifact(
                path=Path("grid/fake.xyz"),
                artifact_type="xyz",
                provenance="test",
            ),
        )
        return GridGenerationAudit(
            result=grid,
            raw_grid_point_count=1,
            sphere_filtered_count=1,
            hull_filtered_count=1,
            final_point_count=1,
            approximate_volume_angstrom3=1.0,
            bounding_box=GridBoundingBox(
                min_x=1.0,
                max_x=1.0,
                min_y=2.0,
                max_y=2.0,
                min_z=3.0,
                max_z=3.0,
            ),
        )

    monkeypatch.setattr(module, "generate_pocket_grid", fake_generate_pocket_grid)
    config_path = _write_basic_inputs(tmp_path)

    run_case_study_grid_generation(
        config_path=config_path,
        settings=_settings(),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert calls == ["pocket1"]


def _write_basic_inputs(tmp_path: Path) -> Path:
    config_path = _write_case(tmp_path)
    _write_ranking(tmp_path, selected="pocket1")
    _write_candidates(tmp_path, [_candidate("pocket1")])
    _write_metric(tmp_path, [_metric("pocket1", recall=0.75, precision=0.5, jaccard=0.4)])
    _write_alpha_spheres(tmp_path, "pocket1", center_x=0.0)
    return config_path


def _write_case(tmp_path: Path) -> Path:
    case_root = tmp_path / "case"
    case_root.mkdir()
    config = gsk3b_8vme_case_study_config().model_copy(
        update={"case_study_root": "case", "structure_path": "input/8VME.pdb"}
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    return config_path


def _write_ranking(
    tmp_path: Path,
    *,
    selected: str,
    max_recall: str | None = None,
    max_jaccard: str | None = None,
) -> None:
    ranking_root = tmp_path / "case" / "ranking"
    ranking_root.mkdir(exist_ok=True)
    summary = RankingSummary(
        target_id="gsk3b-8vme",
        generated_at="2026-08-08T00:00:00+00:00",
        total_candidates=2,
        rankable_candidates=1,
        accepted_candidates=0,
        selected_pocket_id=selected,
        selected_pocket_kind="unmerged",
        selected_final_rank=1,
        selected_ranking_score=0.8,
        selection_reason="fixture selection",
        geometry_only_best_candidate="pocket1",
        max_recall_candidate=max_recall or selected,
        max_jaccard_candidate=max_jaccard or selected,
        max_f1_candidate=selected,
        production_selected_candidate=selected,
    )
    (ranking_root / "ranking_summary.json").write_text(
        json.dumps(summary.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_candidates(tmp_path: Path, candidates: list[PublicationFpocketCandidate]) -> None:
    fpocket_root = tmp_path / "case" / "fpocket"
    fpocket_root.mkdir(exist_ok=True)
    (fpocket_root / "fpocket_candidates.json").write_text(
        json.dumps(
            {"candidates": [candidate.model_dump(mode="json") for candidate in candidates]},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_metric(tmp_path: Path, metrics: list[EvidenceGeometryMetric]) -> None:
    matching_root = tmp_path / "case" / "matching"
    matching_root.mkdir(exist_ok=True)
    (matching_root / "evidence_geometry_metrics.json").write_text(
        json.dumps(
            {"metrics": [metric.model_dump(mode="json") for metric in metrics]},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_alpha_spheres(tmp_path: Path, pocket_id: str, *, center_x: float) -> None:
    alpha_root = tmp_path / "case" / "fpocket" / "alpha_spheres"
    alpha_root.mkdir(parents=True, exist_ok=True)
    (alpha_root / f"{pocket_id}_alpha_spheres.json").write_text(
        json.dumps(
            {
                "alpha_spheres": [
                    {
                        "sphere_id": f"{pocket_id}:s1",
                        "x": center_x,
                        "y": 0.0,
                        "z": 0.0,
                        "radius_angstrom": 1.0,
                    }
                ]
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _candidate(pocket_id: str) -> PublicationFpocketCandidate:
    return PublicationFpocketCandidate(
        pocket_id=pocket_id,
        native_fpocket_rank=int(pocket_id.removeprefix("pocket")),
        fpocket_score=5.0,
        druggability_score=0.5,
        volume=100.0,
        alpha_sphere_count=1,
        pocket_residue_count=1,
        pocket_residues=[
            PocketResidueExport(
                chain_id="A",
                residue_name="LYS",
                residue_number=85,
                normalized_structure_residue_identifier="A:LYS:85",
            )
        ],
        centroid_source="alpha_sphere_derived",
        alpha_sphere_file=f"fpocket/alpha_spheres/{pocket_id}_alpha_spheres.json",
    )


def _metric(
    pocket_id: str,
    *,
    recall: float,
    precision: float = 0.5,
    jaccard: float = 0.4,
) -> EvidenceGeometryMetric:
    return EvidenceGeometryMetric(
        pocket_id=pocket_id,
        fpocket_native_rank=int(pocket_id.removeprefix("pocket")),
        pocket_residue_count=1,
        mapped_literature_residue_count=1,
        matched_residue_count=1,
        matched_literature_residues=["gsk3b-8vme:LYS85"],
        unmatched_mapped_literature_residues=[],
        pocket_only_residue_count=0,
        recall=recall,
        precision=precision,
        jaccard=jaccard,
        f1=0.6,
        evidence_subgroups={
            name: EvidenceSubgroupMetric(
                available_mapped_residues=1,
                matched_residues=1,
                recall=recall,
            )
            for name in [
                "primary_experimental",
                "crystallographic",
                "mutagenesis",
                "ligand_contact",
                "catalytic_functional",
                "multi_article_ge2",
                "multi_article_ge3",
            ]
        },
        matched_article_ids=["paper-a"],
        matched_article_count=1,
        matched_article_fraction=1.0,
        accepted=False,
        rankable=True,
        rejection_reason="jaccard_below_threshold",
    )


def _settings() -> AppSettings:
    return AppSettings(
        grid=GridSettings(
            grid_spacing_angstrom=1.0,
            convex_hull_enabled=False,
            van_der_waals_clash_filtering_enabled=False,
            maximum_grid_points=100,
        )
    )
