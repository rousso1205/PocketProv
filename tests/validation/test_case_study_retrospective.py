from __future__ import annotations

import json
from pathlib import Path

import pytest

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_consolidation import UniqueResidueEvidence
from pocket_platform.validation.case_study_fpocket import (
    PocketResidueExport,
    PublicationFpocketCandidate,
)
from pocket_platform.validation.case_study_mapping import PublicationResidueMapping
from pocket_platform.validation.case_study_matching import (
    EvidenceGeometryMetric,
    EvidenceSubgroupMetric,
)
from pocket_platform.validation.case_study_ranking import RankingSummary, RankingTableRow
from pocket_platform.validation.case_study_retrospective import (
    CaseStudyRetrospectiveValidationError,
    CaseStudyValidationReference,
    run_case_study_retrospective_validation,
)


def test_valid_post_hoc_only_reference_accepted(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path)

    result = run_case_study_retrospective_validation(config_path=config_path)

    assert result.reference.post_hoc_only is True
    assert result.summary.ligand_atom_count == 2
    assert result.summary.leakage_audit_passed is True


def test_post_hoc_only_false_rejected(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path, post_hoc_only=False)

    with pytest.raises(CaseStudyRetrospectiveValidationError):
        run_case_study_retrospective_validation(config_path=config_path)


def test_ligand_identity_read_only_from_validation_reference(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path, ligand_residue_name="ABC")

    result = run_case_study_retrospective_validation(config_path=config_path)

    assert result.summary.ligand_atom_count == 0
    assert (
        result.ligand_pocket_validation.ligand_to_pocket_spatial_coverage.reason
        == "known_ligand_atoms_not_found"
    )


def test_selected_pocket_remains_step9_selected_pocket(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path, selected="pocket2")

    result = run_case_study_retrospective_validation(config_path=config_path)

    assert result.summary.selected_pocket == "pocket2"
    assert result.summary.selected_pocket != "pocket1"


def test_grid_remains_unchanged(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path)
    grid_path = tmp_path / "case" / "grid" / "grid_points.json"
    before = grid_path.read_text(encoding="utf-8")

    run_case_study_retrospective_validation(config_path=config_path)

    assert grid_path.read_text(encoding="utf-8") == before


def test_ligand_coverage_calculation(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path)

    result = run_case_study_retrospective_validation(config_path=config_path)

    assert result.ligand_pocket_validation.ligand_to_pocket_spatial_coverage.value == 1.0
    assert result.ligand_pocket_validation.selected_pocket_alpha_sphere_coverage.value == 1.0
    assert result.ligand_grid_validation.ligand_grid_spatial_coverage.value == 1.0
    assert result.ligand_grid_validation.ligand_box_coverage.value == 1.0


def test_ligand_outside_grid_case(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path, ligand_x=10.0)

    result = run_case_study_retrospective_validation(config_path=config_path)

    assert result.ligand_grid_validation.ligand_atoms_inside_grid_bounds == 0
    assert result.ligand_grid_validation.ligand_atoms_outside_grid_bounds == 2
    assert result.ligand_grid_validation.ligand_box_coverage.value == 0.0


def test_known_site_residue_recall_and_chain_sensitive_matching(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path, known_chain="B")

    result = run_case_study_retrospective_validation(config_path=config_path)

    assert result.known_site_validation.selected_pocket_known_site_recall.value == 0.0
    assert result.known_site_validation.literature_known_site_recall.value == 0.0
    assert result.known_site_validation.integrated_known_site_recall.value == 0.0


def test_candidate_level_ligand_comparison_and_ligand_best(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path)

    result = run_case_study_retrospective_validation(config_path=config_path)

    assert len(result.candidate_validation) == 2
    assert result.candidate_summary.ligand_best_candidate_id == "pocket2"
    assert result.candidate_summary.geometry_rank_of_ligand_best == 2
    assert result.candidate_summary.production_rank_of_ligand_best == 1
    assert result.candidate_summary.rank_improvement == 1
    assert result.candidate_summary.selected_pocket_equals_ligand_best is True


def test_ties_undefined_ligand_best_handled_explicitly(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path, tie_ligand_candidates=True)

    result = run_case_study_retrospective_validation(config_path=config_path)

    assert result.candidate_summary.ligand_best_candidate_status == "ambiguous_tie"
    assert result.candidate_summary.rank_improvement is None
    assert "ligand_best_candidate_tie" in result.candidate_summary.warnings


def test_missing_known_site_reference_does_not_fabricate_metric(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path, known_site=False)

    result = run_case_study_retrospective_validation(config_path=config_path)

    assert result.known_site_validation.known_site_residue_count == 0
    assert result.known_site_validation.integrated_known_site_recall.value is None
    assert (
        result.known_site_validation.integrated_known_site_recall.reason
        == "known_site_residues_not_supplied"
    )


def test_checksum_leakage_audit_detects_upstream_modification(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import pocket_platform.validation.case_study_retrospective as module

    config_path = _write_complete_case(tmp_path)
    original = module._ligand_grid_validation

    def mutating_ligand_grid_validation(*args, **kwargs):  # type: ignore[no-untyped-def]
        grid_path = tmp_path / "case" / "grid" / "grid_points.json"
        grid_path.write_text('{"grid_points": []}\n', encoding="utf-8")
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "_ligand_grid_validation", mutating_ligand_grid_validation)

    with pytest.raises(CaseStudyRetrospectiveValidationError, match="upstream artifact changed"):
        run_case_study_retrospective_validation(config_path=config_path)


def test_deterministic_outputs_and_relative_paths_only(tmp_path: Path) -> None:
    config_path = _write_complete_case(tmp_path)

    run_case_study_retrospective_validation(config_path=config_path)
    first = (tmp_path / "case" / "validation" / "validation_summary.json").read_text(
        encoding="utf-8"
    )
    run_case_study_retrospective_validation(config_path=config_path, overwrite=True)
    second = (tmp_path / "case" / "validation" / "validation_summary.json").read_text(
        encoding="utf-8"
    )

    assert first == second
    output = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (tmp_path / "case" / "validation").glob("*.*")
    )
    assert str(tmp_path).replace("\\", "/") not in output.replace("\\", "/")


def test_frozen_alzheimers8_outputs_remain_untouched(tmp_path: Path) -> None:
    frozen_summary = Path("data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_summary.md")
    before = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    config_path = _write_complete_case(tmp_path)

    run_case_study_retrospective_validation(config_path=config_path)

    after = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    assert after == before


def test_validation_reference_schema_rejects_post_hoc_false() -> None:
    with pytest.raises(ValueError):
        CaseStudyValidationReference.model_validate(
            {
                "target_id": "gsk3b-8vme",
                "pdb_id": "8VME",
                "reference_type": "ligand_and_known_site",
                "ligand": {
                    "residue_name": "LIG",
                    "chain_id": "A",
                    "residue_number": 401,
                },
                "post_hoc_only": False,
            }
        )


def _write_complete_case(
    tmp_path: Path,
    *,
    selected: str = "pocket2",
    ligand_residue_name: str = "LIG",
    ligand_x: float = 0.0,
    known_chain: str | None = "A",
    known_site: bool = True,
    post_hoc_only: bool = True,
    tie_ligand_candidates: bool = False,
) -> Path:
    case_root = tmp_path / "case"
    case_root.mkdir()
    config = gsk3b_8vme_case_study_config().model_copy(
        update={"case_study_root": "case", "structure_path": "input/8VME.pdb"}
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    _write_structure(case_root / "input" / "8VME.pdb", ligand_x=ligand_x)
    _write_reference(
        case_root / "validation" / "validation_reference.json",
        ligand_residue_name=ligand_residue_name,
        known_chain=known_chain,
        known_site=known_site,
        post_hoc_only=post_hoc_only,
    )
    _write_candidates(case_root, tie_ligand_candidates=tie_ligand_candidates)
    _write_matching(case_root)
    _write_mapping(case_root)
    _write_ranking(case_root, selected=selected)
    _write_grid(case_root)
    return config_path


def _write_structure(path: Path, *, ligand_x: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                _hetatm(1, "C1", "LIG", "A", 401, ligand_x, 0.0, 0.0, "C"),
                _hetatm(2, "O1", "LIG", "A", 401, ligand_x + 0.5, 0.0, 0.0, "O"),
                _hetatm(3, "O", "HOH", "A", 500, 0.0, 0.0, 0.0, "O"),
            ]
        ),
        encoding="utf-8",
    )


def _write_reference(
    path: Path,
    *,
    ligand_residue_name: str,
    known_chain: str | None,
    known_site: bool,
    post_hoc_only: bool,
) -> None:
    residues = (
        [
            {
                "chain_id": known_chain,
                "provenance": "fixture",
                "residue_name": "LYS",
                "residue_number": 85,
            }
        ]
        if known_site
        else []
    )
    _write_json(
        path,
        {
            "target_id": "gsk3b-8vme",
            "pdb_id": "8VME",
            "reference_type": "ligand_and_known_site",
            "ligand": {
                "residue_name": ligand_residue_name,
                "chain_id": "A",
                "residue_number": 401,
            },
            "known_site_residues": residues,
            "known_site_residue_provenance": "fixture",
            "post_hoc_only": post_hoc_only,
        },
    )


def _write_candidates(case_root: Path, *, tie_ligand_candidates: bool) -> None:
    fpocket_root = case_root / "fpocket"
    fpocket_root.mkdir()
    candidates = [
        _candidate("pocket1", native_rank=1),
        _candidate("pocket2", native_rank=2),
    ]
    _write_json(
        fpocket_root / "fpocket_candidates.json",
        {"candidates": [candidate.model_dump(mode="json") for candidate in candidates]},
    )
    (fpocket_root / "pocket_residues.csv").write_text(
        "pocket_id,chain,residue_name,residue_number,insertion_code,"
        "normalized_structure_residue_identifier\n"
        "pocket1,A,ASP,133,,A:ASP:133\n"
        "pocket2,A,LYS,85,,A:LYS:85\n",
        encoding="utf-8",
    )
    pocket1_center = 0.0 if tie_ligand_candidates else 10.0
    _write_alpha(
        fpocket_root / "alpha_spheres" / "pocket1_alpha_spheres.json",
        pocket1_center,
    )
    _write_alpha(fpocket_root / "alpha_spheres" / "pocket2_alpha_spheres.json", 0.0)
    _write_json(fpocket_root / "fpocket_summary.json", {"total_pockets_detected": 2})


def _write_matching(case_root: Path) -> None:
    matching_root = case_root / "matching"
    matching_root.mkdir()
    metrics = [
        _metric("pocket1", native_rank=1, jaccard=0.2, f1=0.3, matched=[]),
        _metric("pocket2", native_rank=2, jaccard=0.5, f1=0.8, matched=["u-lys85"]),
    ]
    _write_json(
        matching_root / "evidence_geometry_metrics.json",
        {"metrics": [metric.model_dump(mode="json") for metric in metrics]},
    )


def _write_mapping(case_root: Path) -> None:
    mapping_root = case_root / "mapping"
    mapping_root.mkdir()
    mapping = PublicationResidueMapping(
        unique_residue_id="u-lys85",
        literature_residue_name="LYS",
        literature_residue_number=85,
        normalized_literature_label="Lys85",
        supporting_article_count=1,
        support_category="primary_experimental",
        source_unique_residue=_unique_residue(),
        mapping_status="mapped",
        mapped_chain="A",
        mapped_pdb_residue_name="LYS",
        mapped_pdb_residue_number=85,
        mapped_normalized_label="LYS85",
    )
    _write_json(
        mapping_root / "residue_mapping.json",
        {"mappings": [mapping.model_dump(mode="json")]},
    )


def _write_ranking(case_root: Path, *, selected: str) -> None:
    ranking_root = case_root / "ranking"
    ranking_root.mkdir()
    summary = RankingSummary(
        target_id="gsk3b-8vme",
        generated_at="2026-08-08T00:00:00+00:00",
        total_candidates=2,
        rankable_candidates=2,
        accepted_candidates=1,
        selected_pocket_id=selected,
        selected_pocket_kind="unmerged",
        selected_final_rank=1,
        selected_ranking_score=0.9,
        selection_reason="fixture",
        geometry_only_best_candidate="pocket1",
        max_recall_candidate="pocket2",
        max_jaccard_candidate="pocket2",
        max_f1_candidate="pocket2",
        production_selected_candidate=selected,
    )
    rows = [
        _ranking_row("pocket1", native_rank=1, final_rank=2, selected=selected == "pocket1"),
        _ranking_row("pocket2", native_rank=2, final_rank=1, selected=selected == "pocket2"),
    ]
    _write_json(ranking_root / "ranking_summary.json", summary.model_dump(mode="json"))
    _write_json(
        ranking_root / "ranking_table.json",
        {"ranking_table": [row.model_dump(mode="json") for row in rows]},
    )


def _write_grid(case_root: Path) -> None:
    grid_root = case_root / "grid"
    grid_root.mkdir()
    _write_json(
        grid_root / "grid_points.json",
        {
            "grid_points": [
                {"index": 1, "x": 0.0, "y": 0.0, "z": 0.0},
                {"index": 2, "x": 1.0, "y": 0.0, "z": 0.0},
                {"index": 3, "x": 0.0, "y": 1.0, "z": 0.0},
            ]
        },
    )
    _write_json(grid_root / "grid_summary.json", {"selected_pocket_id": "pocket2"})
    _write_json(grid_root / "docking_box.json", {"center_x": 0.5, "size_x": 1.0})


def _candidate(pocket_id: str, *, native_rank: int) -> PublicationFpocketCandidate:
    residue_name = "LYS" if pocket_id == "pocket2" else "ASP"
    residue_number = 85 if pocket_id == "pocket2" else 133
    return PublicationFpocketCandidate(
        pocket_id=pocket_id,
        native_fpocket_rank=native_rank,
        fpocket_score=5.0,
        druggability_score=0.5,
        volume=100.0,
        alpha_sphere_count=1,
        pocket_residue_count=1,
        pocket_residues=[
            PocketResidueExport(
                chain_id="A",
                residue_name=residue_name,
                residue_number=residue_number,
                normalized_structure_residue_identifier=f"A:{residue_name}:{residue_number}",
            )
        ],
        centroid_source="alpha_sphere_derived",
        alpha_sphere_file=f"fpocket/alpha_spheres/{pocket_id}_alpha_spheres.json",
    )


def _metric(
    pocket_id: str,
    *,
    native_rank: int,
    jaccard: float,
    f1: float,
    matched: list[str],
) -> EvidenceGeometryMetric:
    return EvidenceGeometryMetric(
        pocket_id=pocket_id,
        fpocket_native_rank=native_rank,
        pocket_residue_count=1,
        mapped_literature_residue_count=1,
        matched_residue_count=len(matched),
        matched_literature_residues=matched,
        unmatched_mapped_literature_residues=[] if matched else ["u-lys85"],
        pocket_only_residue_count=0,
        recall=1.0 if matched else 0.0,
        precision=1.0 if matched else 0.0,
        jaccard=jaccard,
        f1=f1,
        evidence_subgroups={
            name: EvidenceSubgroupMetric(
                available_mapped_residues=1,
                matched_residues=len(matched),
                recall=1.0 if matched else 0.0,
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
        matched_article_ids=["paper-a"] if matched else [],
        matched_article_count=1 if matched else 0,
        matched_article_fraction=1.0 if matched else 0.0,
        accepted=bool(matched),
        rankable=bool(matched),
    )


def _ranking_row(
    pocket_id: str,
    *,
    native_rank: int,
    final_rank: int,
    selected: bool,
) -> RankingTableRow:
    return RankingTableRow(
        pocket_id=pocket_id,
        fpocket_native_rank=native_rank,
        rankable=True,
        accepted=True,
        matched_article_count=1,
        production_ranking_score=0.9 if selected else 0.5,
        final_rank=final_rank,
        selected=selected,
        production_explanation="fixture",
    )


def _unique_residue() -> UniqueResidueEvidence:
    return UniqueResidueEvidence(
        unique_residue_id="u-lys85",
        target_id="gsk3b-8vme",
        residue_name="LYS",
        residue_number=85,
        normalized_label="Lys85",
        total_mentions=1,
        supporting_article_count=1,
        supporting_article_ids=["paper-a"],
        evidence_record_ids=["e1"],
        evidence_records=[],
        evidence_types=["crystallographic"],
        experimental_methods=["xray"],
        support_category="primary_experimental",
        crystallographic_support=True,
        ligand_or_substrate_contact_support=True,
        catalytic_or_functional_support=False,
        mutagenesis_support=False,
        regulatory_or_allosteric_support=False,
        review_support=False,
        computational_support=False,
        source_sections=["section-1"],
        explicitly_reported_chains=[],
    )


def _write_alpha(path: Path, center_x: float) -> None:
    _write_json(
        path,
        {
            "alpha_spheres": [
                {
                    "sphere_id": path.stem,
                    "x": center_x,
                    "y": 0.0,
                    "z": 0.0,
                    "radius_angstrom": 1.0,
                }
            ]
        },
    )


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _hetatm(
    serial: int,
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
        f"HETATM{serial:5d} {atom:<4} {resname:>3} {chain}{residue_number:4d}    "
        f"{x:8.3f}{y:8.3f}{z:8.3f}{1.00:6.2f}{20.00:6.2f}          {element:>2}"
    )
