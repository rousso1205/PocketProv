from __future__ import annotations

import csv
import json
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_fpocket import PublicationFpocketCandidate
from pocket_platform.validation.case_study_matching import (
    EvidenceGeometryMetric,
    EvidenceSubgroupMetric,
)
from pocket_platform.validation.case_study_ranking import (
    run_case_study_explainable_ranking,
)


def test_geometry_only_best_candidate_is_preserved(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(
        tmp_path,
        [_candidate("pocket1", rank=1, score=9.0), _candidate("pocket2", rank=2, score=5.0)],
    )
    _write_metrics(
        tmp_path,
        [
            _metric("pocket1", rankable=True, recall=0.2),
            _metric("pocket2", rankable=True, recall=1.0),
        ],
    )

    result = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.geometry_only_best_candidate == "pocket1"
    assert result.summary.production_selected_candidate == "pocket2"
    assert result.summary.geometry_vs_production_agreement is False


def test_production_selected_candidate_follows_scorer_among_rankable_candidates(
    tmp_path: Path,
) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(
        tmp_path,
        [
            _candidate("pocket1", rank=1, score=10.0, druggability=1.0),
            _candidate("pocket2", rank=2, score=5.0, druggability=0.5),
            _candidate("pocket3", rank=3, score=1.0, druggability=0.1),
        ],
    )
    _write_metrics(
        tmp_path,
        [
            _metric("pocket1", rankable=False, recall=0.0, precision=0.0, jaccard=0.0),
            _metric("pocket2", rankable=True, recall=0.9, precision=0.8, jaccard=0.7),
            _metric("pocket3", rankable=True, recall=0.4, precision=0.2, jaccard=0.1),
        ],
    )

    result = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    selected = next(row for row in result.table if row.selected)
    assert selected.pocket_id == "pocket2"
    assert selected.final_rank == 1
    assert next(row for row in result.table if row.pocket_id == "pocket1").final_rank is None


def test_maximum_metrics_can_differ_from_selected_pocket(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(
        tmp_path,
        [
            _candidate("pocket1", rank=1, score=10.0, druggability=1.0),
            _candidate("pocket2", rank=2, score=1.0, druggability=0.1),
        ],
    )
    _write_metrics(
        tmp_path,
        [
            _metric("pocket1", rankable=True, recall=0.5, precision=1.0, jaccard=0.5),
            _metric("pocket2", rankable=True, recall=1.0, precision=0.1, jaccard=0.1),
        ],
    )

    result = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.production_selected_candidate == "pocket1"
    assert result.summary.max_recall_candidate == "pocket2"
    assert result.summary.recall_vs_production_agreement is False
    assert "max_recall_candidate" in result.explanation.metric_selection_disagreements


def test_rejection_reason_and_score_label_are_preserved(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(tmp_path, [_candidate("pocket1", rank=1)])
    _write_metrics(
        tmp_path,
        [
            _metric(
                "pocket1",
                rankable=True,
                accepted=False,
                rejection_reason="jaccard_below_threshold",
            )
        ],
    )

    row = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    ).table[0]

    assert row.rejection_reason == "jaccard_below_threshold"
    assert row.ranking_score_label == "score_not_probability"


def test_ranking_components_mark_used_and_descriptive_metrics(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(tmp_path, [_candidate("pocket1", rank=1)])
    _write_metrics(tmp_path, [_metric("pocket1", rankable=True)])

    row = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    ).table[0]

    components = {component.component_name: component for component in row.ranking_components}
    assert components["literature_recall"].used_in_ranking is True
    assert components["literature_recall"].weight == 0.3
    assert components["f1"].used_in_ranking is False
    assert components["f1"].contribution is None
    assert components["f1"].contribution_unavailable == (
        "descriptive_metric_not_used_by_production_scorer"
    )


def test_no_fabricated_contribution_for_missing_production_component(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(tmp_path, [_candidate("pocket1", rank=1)])
    _write_metrics(tmp_path, [_metric("pocket1", rankable=True)])

    row = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    ).table[0]

    mapping_quality = next(
        component
        for component in row.ranking_components
        if component.component_name == "mapping_quality"
    )
    assert mapping_quality.used_in_ranking is False
    assert mapping_quality.contribution is None
    assert mapping_quality.contribution_unavailable == "missing"


def test_policy_variants_are_exported_without_unconfigured_evaluation(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(tmp_path, [_candidate("pocket1", rank=1)])
    _write_metrics(tmp_path, [_metric("pocket1", rankable=True)])

    summary = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    ).summary

    policies = {policy.policy_name: policy for policy in summary.policy_variants}
    assert policies["production_rankable_policy"].status == "evaluated"
    assert policies["baseline_hard_threshold"].status == "not_configured_for_case_study"
    assert policies["recall_driven"].status == "not_configured_for_case_study"
    assert policies["mmef"].status == "not_configured_for_case_study"


def test_ties_are_deterministic_by_existing_scorer_order(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(
        tmp_path,
        [_candidate("pocket2", rank=2, score=1.0), _candidate("pocket1", rank=1, score=1.0)],
    )
    _write_metrics(
        tmp_path,
        [_metric("pocket2", rankable=True), _metric("pocket1", rankable=True)],
    )

    result = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.selected_pocket_id == "pocket1"
    assert [row.pocket_id for row in result.table] == ["pocket1", "pocket2"]


def test_outputs_are_relative_and_no_ligand_reference_is_consulted(tmp_path: Path) -> None:
    frozen_summary = Path("data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_summary.md")
    before = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    config_path = _write_case(tmp_path)
    _write_candidates(tmp_path, [_candidate("pocket1", rank=1)])
    _write_metrics(tmp_path, [_metric("pocket1", rankable=True)])
    validation_root = tmp_path / "case" / "validation"
    validation_root.mkdir()
    (validation_root / "validation_reference.json").write_text(
        json.dumps({"known_ligand_resnames": ["LIG"]}),
        encoding="utf-8",
    )

    run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    output = (tmp_path / "case" / "ranking" / "ranking_summary.json").read_text(
        encoding="utf-8"
    )
    assert str(tmp_path).replace("\\", "/") not in output.replace("\\", "/")
    assert "known_ligand_resnames" not in output
    after = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    assert after == before


def test_fpocket_geometry_is_not_regenerated_or_modified(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(tmp_path, [_candidate("pocket1", rank=1)])
    _write_metrics(tmp_path, [_metric("pocket1", rankable=True, recall=0.5)])
    fpocket_path = tmp_path / "case" / "fpocket" / "fpocket_candidates.json"
    before = fpocket_path.read_text(encoding="utf-8")

    first = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )
    _write_metrics(tmp_path, [_metric("pocket1", rankable=True, recall=1.0)])
    second = run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
        overwrite=True,
    )

    assert first.table[0].recall == 0.5
    assert second.table[0].recall == 1.0
    assert fpocket_path.read_text(encoding="utf-8") == before


def test_csv_output_contains_publication_table_columns(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_candidates(tmp_path, [_candidate("pocket1", rank=1)])
    _write_metrics(tmp_path, [_metric("pocket1", rankable=True)])

    run_case_study_explainable_ranking(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    rows = list(
        csv.DictReader(
            (tmp_path / "case" / "ranking" / "ranking_table.csv")
            .read_text(encoding="utf-8")
            .splitlines()
        )
    )
    assert rows[0]["pocket_id"] == "pocket1"
    assert rows[0]["ranking_score_label"] == "score_not_probability"
    assert rows[0]["selected"] == "true"


def _write_case(tmp_path: Path) -> Path:
    case_root = tmp_path / "case"
    case_root.mkdir()
    config = gsk3b_8vme_case_study_config().model_copy(
        update={"case_study_root": "case", "structure_path": "input/8VME.pdb"}
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    return config_path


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


def _write_metrics(tmp_path: Path, metrics: list[EvidenceGeometryMetric]) -> None:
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


def _candidate(
    pocket_id: str,
    *,
    rank: int,
    score: float | None = 5.0,
    druggability: float | None = 0.5,
) -> PublicationFpocketCandidate:
    return PublicationFpocketCandidate(
        pocket_id=pocket_id,
        native_fpocket_rank=rank,
        fpocket_score=score,
        druggability_score=druggability,
        volume=100.0,
        alpha_sphere_count=2,
        pocket_residue_count=2,
        centroid_source="unavailable",
    )


def _metric(
    pocket_id: str,
    *,
    rankable: bool,
    accepted: bool = False,
    recall: float | None = 0.8,
    precision: float | None = 0.5,
    jaccard: float | None = 0.4,
    f1: float | None = 0.615,
    rejection_reason: str | None = "jaccard_below_threshold",
) -> EvidenceGeometryMetric:
    matched = 1 if rankable else 0
    return EvidenceGeometryMetric(
        pocket_id=pocket_id,
        fpocket_native_rank=int(pocket_id.removeprefix("pocket")),
        fpocket_score=5.0,
        druggability_score=0.5,
        pocket_residue_count=2,
        mapped_literature_residue_count=2,
        matched_residue_count=matched,
        matched_literature_residues=["gsk3b-8vme:LYS85"] if rankable else [],
        unmatched_mapped_literature_residues=["gsk3b-8vme:ASP133"],
        pocket_only_residue_count=1,
        recall=recall,
        precision=precision,
        jaccard=jaccard,
        f1=f1,
        evidence_subgroups=_subgroups(recall),
        matched_article_ids=["paper-a"] if rankable else [],
        matched_article_count=1 if rankable else 0,
        matched_article_fraction=0.5 if rankable else 0.0,
        accepted=accepted,
        rankable=rankable,
        rejection_reason=None if accepted else rejection_reason,
    )


def _subgroups(recall: float | None) -> dict[str, EvidenceSubgroupMetric]:
    value = recall if recall is not None else 0.0
    return {
        name: EvidenceSubgroupMetric(
            available_mapped_residues=1,
            matched_residues=1 if value > 0 else 0,
            recall=value,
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
    }
