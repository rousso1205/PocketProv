from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import pocket_platform.validation.stage8 as stage8_module
from pocket_platform.config import AppSettings, FileInputSettings, GridSettings
from pocket_platform.exceptions import LLMTimeoutError
from pocket_platform.jobs.artifacts import add_artifact_to_manifest, create_file_artifact
from pocket_platform.jobs.manager import JobManager
from pocket_platform.orchestration.pipeline import AnalysisPipelineRequest
from pocket_platform.orchestration.stages import StageRecord
from pocket_platform.ranking.scorer import RankedPocket
from pocket_platform.schemas.common import (
    AtomCoordinate,
    EvidenceSpan,
    FileArtifact,
    ResidueIdentity,
)
from pocket_platform.schemas.grid import GridGenerationResult, GridPoint, GridSpecification
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureExtractionResult,
    LiteratureRefinementResult,
    PaperRelevance,
)
from pocket_platform.validation.stage8 import (
    EXPECTED_STAGE8_RESIDUES,
    Stage8PreflightCheck,
    Stage8PreflightReport,
    Stage8TargetConfig,
    load_stage8_target_config,
    run_stage8_end_to_end_validation,
    stage8_refinement_callback,
)


def test_stage8_successful_full_orchestration_writes_required_outputs(tmp_path: Path) -> None:
    result = run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=tmp_path / "stage8",
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(),
    )

    metrics = read_json(tmp_path / "stage8" / "stage8_metrics.json")
    state = read_json(tmp_path / "stage8" / "pipeline_state.json")
    manifest = read_json(tmp_path / "stage8" / "job_manifest.json")

    assert result.exit_code == 0
    assert result.stage_passed is True
    assert all((tmp_path / "stage8" / name).exists() for name in REQUIRED_SUCCESS_OUTPUTS)
    assert metrics["technical_success"] is True
    assert metrics["post_hoc_validation_metrics"]["label"] == "post_hoc_validation_metrics"
    assert metrics["post_hoc_validation_metrics"]["top_unique_residue_recall"] == 1.0
    assert metrics["best_geometric_candidate_id"] == "pocket-1"
    assert metrics["best_geometric_recall"] == 1.0
    assert metrics["best_geometric_precision"] == 0.32
    assert metrics["best_geometric_jaccard"] == 0.15
    assert metrics["best_geometric_acceptance_failure_reason"] is None
    assert metrics["strict_acceptance_passed"] is True
    assert metrics["rankable_geometric_match_count"] == 2
    assert metrics["geometric_validation_success"] is True
    assert len(state["match_audits"]) == 2
    assert state["ranking_explanations"][0]["score_label"] == "score_not_probability"
    assert any(item["artifact_id"] == "grid:docking_box" for item in manifest)
    assert any(item["artifact_id"] == "grid:vina_conf" for item in manifest)


def test_stage8_accepts_parameterized_target_identity(tmp_path: Path) -> None:
    captured: list[AnalysisPipelineRequest] = []
    target_config = Stage8TargetConfig(
        target_id="dhodh-6oc0",
        target_name="Dihydroorotate dehydrogenase",
        gene_symbol="DHODH",
        uniprot_id="Q02127",
        target_aliases=["DHODH", "Q02127"],
        target_sequence="MAAA",
        target_sequence_id="Q02127-canonical",
        expected_residues=("Arg136", "Tyr356"),
    )

    result = run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=tmp_path / "stage8",
        target_config=target_config,
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(request_sink=captured),
    )

    state = read_json(tmp_path / "stage8" / "pipeline_state.json")
    metrics = read_json(tmp_path / "stage8" / "stage8_metrics.json")
    request = captured[0]

    assert result.exit_code == 1
    assert request.target_name == "Dihydroorotate dehydrogenase"
    assert request.gene_symbol == "DHODH"
    assert request.uniprot_id == "Q02127"
    assert request.target_aliases == ["DHODH", "Q02127"]
    assert request.target_sequence == "MAAA"
    assert request.target_sequence_id == "Q02127-canonical"
    assert request.structure_file.artifact_id == "validation:dhodh-6oc0:stage8:structure"
    assert request.paper_files[0].artifact_id == "validation:dhodh-6oc0:stage8:paper"
    assert state["target"]["target_id"] == "dhodh-6oc0"
    assert state["target"]["target_sequence_id"] == "Q02127-canonical"
    assert metrics["post_hoc_validation_metrics"]["expected_residues"] == [
        "Arg136",
        "Tyr356",
    ]
    assert "top_unique_residue_recall_below_0.75" in metrics["failed_checks"]


def test_stage8_without_expected_residues_does_not_apply_post_hoc_recall_gate(
    tmp_path: Path,
) -> None:
    result = run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=tmp_path / "stage8",
        target_config=Stage8TargetConfig(target_name="Untuned target"),
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(),
    )

    metrics = read_json(tmp_path / "stage8" / "stage8_metrics.json")
    summary = (tmp_path / "stage8" / "stage8_summary.md").read_text(encoding="utf-8")

    assert result.stage_passed is True
    assert metrics["post_hoc_validation_metrics"]["status"] == "not_configured"
    assert metrics["post_hoc_validation_metrics"]["top_unique_residue_recall"] is None
    assert "top_unique_residue_recall_below_0.75" not in metrics["failed_checks"]
    assert "Top unique-residue recall: not configured" in summary


def test_stage8_target_config_loader_deduplicates_audit_fields(tmp_path: Path) -> None:
    path = tmp_path / "target.json"
    path.write_text(
        json.dumps(
            {
                "target_name": "Example target",
                "gene_symbol": "EX1",
                "target_aliases": ["EX1", "ex1", "Example"],
                "expected_residues": ["Lys85", "Lys85", "Asp133"],
            }
        ),
        encoding="utf-8",
    )

    config = load_stage8_target_config(path)

    assert config.safe_target_id == "ex1"
    assert config.target_aliases == ["EX1", "Example"]
    assert config.expected_residues == ("Asp133", "Lys85")


def test_stage8_failed_preflight_creates_no_scientific_job_outputs(tmp_path: Path) -> None:
    report_dir = tmp_path / "stage8"
    result = run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=report_dir,
        settings=settings(tmp_path),
        preflight_runner=preflight(False, "ollama_unavailable"),
        pipeline_factory=fake_pipeline_factory(),
    )

    assert result.exit_code == 1
    assert result.job_id is None
    assert (report_dir / "preflight.json").exists()
    assert not (report_dir / "pipeline_state.json").exists()
    assert not (tmp_path / "jobs").exists()


@pytest.mark.parametrize(
    ("stage_name", "expected_failure"),
    [
        ("parse_pdfs_with_grobid", "technical_execution_failed"),
        ("assess_paper_relevance", "technical_execution_failed"),
        ("run_and_parse_fpocket", "technical_execution_failed"),
    ],
)
def test_stage8_technical_stage_failures_are_reported(
    tmp_path: Path,
    stage_name: str,
    expected_failure: str,
) -> None:
    result = run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=tmp_path / "stage8",
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(failed_stage=stage_name),
    )

    metrics = read_json(tmp_path / "stage8" / "stage8_metrics.json")
    state = read_json(tmp_path / "stage8" / "pipeline_state.json")

    assert result.exit_code == 1
    assert metrics["technical_success"] is False
    assert expected_failure in metrics["failed_checks"]
    assert any(item["status"] == "skipped" for item in state["stages"])


def test_stage8_records_stage2_fallback_policy(tmp_path: Path) -> None:
    result = run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=tmp_path / "stage8",
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(fallback=True),
    )

    metrics = read_json(tmp_path / "stage8" / "stage8_metrics.json")
    state = read_json(tmp_path / "stage8" / "pipeline_state.json")

    assert result.stage_passed is True
    assert metrics["fallback_policy"]["fallback_policy_invoked"] is True
    assert state["fallback_policy"][0]["fallback_policy_name"] == "stage8_test_fallback"


def test_stage8_refinement_timeout_invokes_explicit_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class TimeoutRefinementStage:
        def __init__(self, *args, **kwargs) -> None:
            _ = (args, kwargs)

        def refine(self, **kwargs):
            _ = kwargs
            raise LLMTimeoutError("LLM request timed out")

    monkeypatch.setattr(stage8_module, "LiteratureRefinementStage", TimeoutRefinementStage)
    fallback_audits = []
    callback = stage8_refinement_callback(
        settings=settings(tmp_path),
        llm_client=SimpleNamespace(),
        requested_target="GSK3B",
        target_aliases=["GSK3B"],
        fallback_audits=fallback_audits,
    )
    accepted = mention(1, "Lys85")
    extraction = literature_extraction([accepted])
    attribution = LiteratureRefinementResult(
        article_id="paper1",
        requested_target="GSK3B",
        target_aliases=["GSK3B"],
        accepted_mentions=[accepted],
        rejected_mentions=[],
        literature_pockets=[literature_pocket([accepted])],
    )

    result = callback(
        [SimpleNamespace(article=SimpleNamespace(metadata=SimpleNamespace(paper_id="paper1")))],
        [extraction],
        [attribution],
    )

    assert [item.mention_id for item in result[0].accepted_mentions] == ["candidate-1"]
    assert fallback_audits[0].refinement_stage_status == "failed_timeout"
    assert fallback_audits[0].fallback_policy_invoked is True
    assert fallback_audits[0].fallback_policy_name == "stage8_deterministic_refinement_fallback"
    assert fallback_audits[0].fallback_reason == "refinement_timeout"
    assert fallback_audits[0].fallback_source_stage == "refinement"


@pytest.mark.parametrize(
    ("option", "failure"),
    [
        ({"no_mapping": True}, "structure_mapping_failed"),
        ({"no_matching": True}, "matching_pocket_missing"),
        ({"no_ranking": True}, "rankable_result_missing"),
        ({"empty_grid": True}, "empty_final_grid"),
        ({"low_recall": True}, "top_unique_residue_recall_below_0.75"),
    ],
)
def test_stage8_scientific_failures_are_separate_from_technical_failures(
    tmp_path: Path,
    option: dict[str, bool],
    failure: str,
) -> None:
    result = run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=tmp_path / "stage8",
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(**option),
    )

    metrics = read_json(tmp_path / "stage8" / "stage8_metrics.json")

    assert result.exit_code == 1
    assert metrics["technical_success"] is True
    assert failure in metrics["failed_checks"]


def test_stage8_distinguishes_strict_acceptance_from_rankable_geometry(
    tmp_path: Path,
) -> None:
    result = run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=tmp_path / "stage8",
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(no_accepted_matching=True),
    )

    metrics = read_json(tmp_path / "stage8" / "stage8_metrics.json")
    state = read_json(tmp_path / "stage8" / "pipeline_state.json")
    summary = (tmp_path / "stage8" / "stage8_summary.md").read_text(encoding="utf-8")

    assert result.exit_code == 1
    assert metrics["technical_success"] is True
    assert metrics["scientific_validation_passed"] is False
    assert metrics["matching_pocket_count"] == 0
    assert metrics["strict_acceptance_passed"] is False
    assert metrics["rankable_geometric_match_count"] == 2
    assert metrics["geometric_validation_success"] is True
    assert metrics["rankable_result"] is True
    assert metrics["selected_geometry_resolved"] is True
    assert metrics["final_grid_point_count"] > 0
    assert metrics["failed_checks"] == ["matching_pocket_missing"]
    assert metrics["best_geometric_candidate_id"] == "pocket-1"
    assert metrics["best_geometric_acceptance_failure_reason"] == "jaccard_below_threshold"
    assert len(state["match_audits"]) == 2
    assert state["match_audits"][0]["rejection_reason"] == "jaccard_below_threshold"
    assert "- Strict accepted matches: 0" in summary
    assert "- Rankable geometric matches: 2" in summary
    assert "- Geometric validation success: yes" in summary


@pytest.mark.parametrize("selected_kind", ["merged", "unmerged"])
def test_stage8_supports_merged_and_unmerged_selected_results(
    tmp_path: Path,
    selected_kind: str,
) -> None:
    run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=tmp_path / "stage8",
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(selected_kind=selected_kind),
    )

    metrics = read_json(tmp_path / "stage8" / "stage8_metrics.json")

    assert metrics["selected_pocket_kind"] == selected_kind
    assert metrics["selected_geometry_resolved"] is True


def test_stage8_replaces_stale_outputs_and_does_not_reference_old_fpocket_dir(
    tmp_path: Path,
) -> None:
    report_dir = tmp_path / "stage8"
    report_dir.mkdir()
    (report_dir / "stage8_summary.md").write_text("stale 6AE3_out", encoding="utf-8")

    run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=report_dir,
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(),
    )

    combined = "\n".join(path.read_text(encoding="utf-8") for path in report_dir.iterdir())
    assert "stale" not in combined
    assert "6AE3_out" not in combined


def test_stage8_outputs_have_no_absolute_paths_or_secrets_or_ligand_use(tmp_path: Path) -> None:
    report_dir = tmp_path / "stage8"
    run_stage8_end_to_end_validation(
        pdf_path=write_pdf(tmp_path),
        structure_path=write_pdb(tmp_path),
        report_directory=report_dir,
        settings=settings(tmp_path),
        preflight_runner=preflight(True),
        pipeline_factory=fake_pipeline_factory(),
    )

    combined = "\n".join(path.read_text(encoding="utf-8") for path in report_dir.iterdir())
    metrics = read_json(report_dir / "stage8_metrics.json")

    assert str(tmp_path) not in combined
    assert "SECRET" not in combined
    assert metrics["ligand_coordinate_use"] is False
    assert metrics["no_absolute_paths_in_final_reports"] is True


REQUIRED_SUCCESS_OUTPUTS = {
    "preflight.json",
    "pipeline_state.json",
    "job_manifest.json",
    "stage8_metrics.json",
    "stage8_summary.md",
    "complete_report.json",
    "complete_report.md",
}


def fake_pipeline_factory(
    *,
    failed_stage: str | None = None,
    fallback: bool = False,
    no_mapping: bool = False,
    no_matching: bool = False,
    no_accepted_matching: bool = False,
    no_ranking: bool = False,
    empty_grid: bool = False,
    low_recall: bool = False,
    selected_kind: str = "unmerged",
    request_sink: list[AnalysisPipelineRequest] | None = None,
):
    def factory(deps):
        class FakePipeline:
            def run(self, request: AnalysisPipelineRequest):
                if request_sink is not None:
                    request_sink.append(request)
                manager = JobManager(deps.settings)
                workspace = manager.create_job()
                structure = artifact(workspace, "input/6AE3.pdb", "pdb", "structure")
                paper = artifact(workspace, "input/paper.pdf", "pdf", "paper")
                state = SimpleNamespace(
                    registered_inputs=SimpleNamespace(
                        workspace=workspace,
                        structure_artifact=structure,
                        paper_artifacts=[paper],
                    ),
                    relevance_results=[] if failed_stage else [SimpleNamespace(is_relevant=True)],
                    refinement_results=refinements(low_recall=low_recall),
                    sequence_mapping=None
                    if no_mapping
                    else SimpleNamespace(
                        mapping_result=SimpleNamespace(residue_mappings=[object()])
                    ),
                    fpocket_execution=SimpleNamespace(
                        run_result=SimpleNamespace(candidates=[object(), object()])
                    ),
                    match_audits=match_audits(
                        no_matching=no_matching,
                        no_accepted_matching=no_accepted_matching,
                    ),
                    ranking_result=None
                    if no_ranking
                    else SimpleNamespace(ranked_pockets=[ranked(selected_kind)]),
                    selected_ranked_pocket=None if no_ranking else ranked(selected_kind),
                    grid_audit=grid(empty=empty_grid),
                    grid_exports=[],
                    complete_report={"job": {"job_id": workspace.job_id}},
                )
                if fallback:
                    from pocket_platform.validation.refinement_policy import (
                        RefinementFallbackAudit,
                    )

                    state.fallback_audit = RefinementFallbackAudit(
                        refinement_stage_status="completed",
                        refinement_output_usable=False,
                        fallback_policy_invoked=True,
                        fallback_policy_name="stage8_test_fallback",
                        fallback_reason="empty_pocket_membership",
                        fallback_source_stage="target_attribution_and_initial_extraction",
                    )
                stages = stage_records(failed_stage)
                result = SimpleNamespace(
                    job_id=workspace.job_id,
                    stages=stages,
                    state=state,
                    report=state.complete_report if failed_stage is None else None,
                )
                if fallback:
                    deps.refine_literature = lambda *_: None
                return result

        return FakePipeline()

    if fallback:
        original = factory

        def factory_with_fallback(deps):
            pipeline = original(deps)
            old_run = pipeline.run

            def run(request):
                result = old_run(request)
                deps_refine_audits = getattr(result.state, "fallback_audit", None)
                if deps_refine_audits is not None:
                    # Exercise the Stage 8 sidecar path without invoking an LLM.
                    result.stage8_extra_fallback = deps_refine_audits
                return result

            pipeline.run = run
            return pipeline

        return factory_with_fallback
    return factory


def match_audits(*, no_matching: bool, no_accepted_matching: bool):
    if no_matching:
        return []
    first_accepted = not no_accepted_matching
    first_rejection = None if first_accepted else "jaccard_below_threshold"
    return [
        stage8_match_audit(
            "pocket-1",
            accepted=first_accepted,
            rejection_reason=first_rejection,
        ),
        stage8_match_audit(
            "pocket-2",
            accepted=False,
            rejection_reason="jaccard_below_threshold",
            recall=1.0,
            precision=0.25,
            jaccard=0.12,
        ),
    ]


def stage_records(failed_stage: str | None) -> list[StageRecord]:
    names = [
        "validate_and_register_inputs",
        "parse_pdfs_with_grobid",
        "clean_article_text",
        "assess_paper_relevance",
        "extract_literature_pockets",
        "deterministic_residue_filtering",
        "clause_level_target_attribution",
        "refinement",
        "parse_protein_structure",
        "sequence_aware_mapping",
        "spatial_clustering_interface_resolution",
        "run_and_parse_fpocket",
        "match_literature_pockets_to_fpocket",
        "evaluate_and_apply_merges",
        "normalize_descriptors",
        "rank_candidates",
        "generate_final_grid",
        "export_complete_report",
    ]
    records = []
    failed = False
    for name in names:
        if failed:
            records.append(stage(name, "skipped", skipped_reason="required upstream stage failed"))
            continue
        if name == failed_stage:
            records.append(stage(name, "failed", errors=[f"{name}: fake failure"]))
            failed = True
            continue
        records.append(stage(name, "succeeded"))
    return records


def stage(
    name: str,
    status: str,
    *,
    errors: list[str] | None = None,
    skipped_reason: str | None = None,
) -> StageRecord:
    now = datetime.now(UTC)
    return StageRecord(
        stage_name=name,
        status=status,
        started_at=now,
        ended_at=now,
        duration_seconds=0.0,
        errors=errors or [],
        skipped_reason=skipped_reason,
    )


def refinements(*, low_recall: bool) -> list[LiteratureRefinementResult]:
    notations = list(EXPECTED_STAGE8_RESIDUES)
    if low_recall:
        notations = notations[:2]
    mentions = [mention(index, notation) for index, notation in enumerate(notations, start=1)]
    return [
        LiteratureRefinementResult(
            article_id="paper1",
            requested_target="GSK3B",
            accepted_mentions=mentions,
            rejected_mentions=[],
            literature_pockets=[],
        )
    ]


def literature_extraction(mentions: list[ExtractedResidueMention]) -> LiteratureExtractionResult:
    return LiteratureExtractionResult(
        article_id="paper1",
        relevance=PaperRelevance(
            paper_id="paper1",
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            confidence=0.9,
            evidence=[EvidenceSpan(text="Lys85 binds.", source_id="section-1")],
        ),
        pockets=[literature_pocket(mentions)],
    )


def literature_pocket(mentions: list[ExtractedResidueMention]) -> ExtractedLiteraturePocket:
    return ExtractedLiteraturePocket(
        pocket_id="pocket-1",
        name="Binding pocket",
        evidence=[EvidenceSpan(text="Lys85 binds.", source_id="section-1")],
        residue_mentions=mentions,
    )


def mention(index: int, notation: str) -> ExtractedResidueMention:
    residue_name = notation[:3].upper()
    residue_number = int("".join(character for character in notation if character.isdigit()))
    return ExtractedResidueMention(
        mention_id=f"candidate-{index}",
        residue=ResidueIdentity(residue_name=residue_name, residue_number=residue_number),
        source_notation=notation,
        attributed_target="GSK3B",
        confidence=0.9,
        evidence=EvidenceSpan(text=f"{notation} binds.", source_id="section-1"),
    )


def ranked(kind: str) -> RankedPocket:
    return RankedPocket(
        rank=1,
        pocket_id="merged-1" if kind == "merged" else "pocket-1",
        pocket_kind=kind,
        ranking_score=0.9,
        components=[],
        explanation="Selected by fake Stage 8 pipeline.",
        provenance="test",
    )


def stage8_match_audit(
    candidate_id: str,
    *,
    accepted: bool,
    rejection_reason: str | None = None,
    recall: float = 1.0,
    precision: float = 0.32,
    jaccard: float = 0.15,
):
    return SimpleNamespace(
        accepted=accepted,
        rejection_reason=rejection_reason,
        match_result=SimpleNamespace(
            metrics=SimpleNamespace(
                matched_literature_residue_count=1 if recall > 0 else 0,
                literature_recall=recall,
                candidate_precision=precision,
                jaccard_similarity=jaccard,
            ),
            fpocket_candidate=SimpleNamespace(candidate_id=candidate_id),
            warnings=[],
        ),
    )


def grid(*, empty: bool):
    points = [] if empty else grid_points()
    return SimpleNamespace(
        result=GridGenerationResult(
            grid_id="grid1",
            specification=GridSpecification(spacing_angstrom=1.5),
            source_pocket={
                "kind": "unmerged",
                "selected_result_id": "pocket-1",
                "source_component_ids": ["pocket-1"],
            },
            points=points,
            grid_artifact=FileArtifact(
                path=Path("grid/grid1.xyz"),
                artifact_type="xyz",
                provenance="test",
            ),
        )
    )


def grid_points() -> list[GridPoint]:
    return [
        GridPoint(coordinate=AtomCoordinate(x=0.0, y=0.0, z=0.0)),
        GridPoint(coordinate=AtomCoordinate(x=2.0, y=2.0, z=2.0)),
    ]


def artifact(workspace, relative_path: str, artifact_type: str, artifact_id: str):
    path = workspace.job_directory / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"test")
    item = create_file_artifact(
        job_directory=workspace.job_directory,
        saved_path=path,
        artifact_type=artifact_type,
        provenance="test",
        artifact_id=artifact_id,
    )
    add_artifact_to_manifest(workspace.job_directory, item)
    return item


def preflight(passed: bool, category: str | None = None):
    def runner(
        pdf_path: Path,
        structure_path: Path,
        report_directory: Path,
        settings: AppSettings,
    ) -> Stage8PreflightReport:
        _ = (pdf_path, structure_path, report_directory, settings)
        return Stage8PreflightReport(
            passed=passed,
            checked_at=datetime.now(UTC),
            checks=[
                Stage8PreflightCheck(
                    name="fake",
                    passed=passed,
                    failure_category=None if passed else category,
                )
            ],
        )

    return runner


def settings(tmp_path: Path) -> AppSettings:
    return AppSettings(
        file_inputs=FileInputSettings(job_root_directory=tmp_path / "jobs"),
        grid=GridSettings(
            grid_spacing_angstrom=1.5,
            convex_hull_enabled=False,
            van_der_waals_clash_filtering_enabled=False,
            maximum_grid_points=10_000,
        ),
    )


def write_pdf(tmp_path: Path) -> Path:
    path = tmp_path / "paper.pdf"
    path.write_bytes(b"%PDF-1.7\n")
    return path


def write_pdb(tmp_path: Path) -> Path:
    path = tmp_path / "6AE3.pdb"
    path.write_text("ATOM      1  CA  LYS A  85       0.000   0.000   0.000\nEND\n")
    return path


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))
