from pathlib import Path

from pocket_platform.exceptions import (
    FpocketNonZeroExitError,
    GrobidResponseError,
    MalformedLLMResponseError,
    SchemaValidationError,
)
from pocket_platform.grid.generator import GridGenerationAudit
from pocket_platform.orchestration.pipeline import AnalysisPipeline
from pocket_platform.schemas.common import FileArtifact
from tests.orchestration.test_pipeline import (
    relevance,
    request,
    success_dependencies,
)


def test_irrelevant_paper_stops_literature_extraction(tmp_path: Path) -> None:
    deps = success_dependencies(tmp_path)
    deps.classify_relevance = lambda results: [relevance(False)]

    result = AnalysisPipeline(deps).run(request())

    assert result.report is None
    failed = next(
        stage for stage in result.stages if stage.stage_name == "extract_literature_pockets"
    )
    assert failed.status == "failed"
    assert "no relevant papers" in failed.errors[0]
    assert result.state.grobid_results
    assert _stage(result, "parse_protein_structure").status == "skipped"


def test_malformed_llm_stage_records_failure_and_skips_downstream(tmp_path: Path) -> None:
    deps = success_dependencies(tmp_path)

    def fail_relevance(results: object) -> object:
        raise MalformedLLMResponseError("malformed relevance JSON")

    deps.classify_relevance = fail_relevance

    result = AnalysisPipeline(deps).run(request())

    assert _stage(result, "assess_paper_relevance").status == "failed"
    assert _stage(result, "extract_literature_pockets").status == "skipped"


def test_grobid_failure_preserves_registered_inputs(tmp_path: Path) -> None:
    deps = success_dependencies(tmp_path)

    def fail_grobid(registered: object) -> object:
        raise GrobidResponseError("GROBID 500")

    deps.parse_pdfs = fail_grobid

    result = AnalysisPipeline(deps).run(request())

    assert _stage(result, "parse_pdfs_with_grobid").status == "failed"
    assert result.state.registered_inputs is not None
    assert result.state.registered_inputs.structure_artifact.path == Path("input/target.pdb")


def test_structure_parse_failure_stops_mapping(tmp_path: Path) -> None:
    deps = success_dependencies(tmp_path)

    def fail_structure(registered: object) -> object:
        raise SchemaValidationError("bad structure")

    deps.parse_structure = fail_structure

    result = AnalysisPipeline(deps).run(request())

    assert _stage(result, "parse_protein_structure").status == "failed"
    assert _stage(result, "sequence_aware_mapping").status == "skipped"


def test_fpocket_failure_stops_matching(tmp_path: Path) -> None:
    deps = success_dependencies(tmp_path)

    def fail_fpocket(registered: object) -> object:
        raise FpocketNonZeroExitError("fpocket failed")

    deps.run_fpocket = fail_fpocket

    result = AnalysisPipeline(deps).run(request())

    assert _stage(result, "run_and_parse_fpocket").status == "failed"
    assert _stage(result, "match_literature_pockets_to_fpocket").status == "skipped"


def test_no_matching_pocket_stops_before_merging(tmp_path: Path) -> None:
    deps = success_dependencies(tmp_path)
    deps.match_pockets = lambda refined, mapping, structure, candidates: []

    result = AnalysisPipeline(deps).run(request())

    assert _stage(result, "match_literature_pockets_to_fpocket").status == "failed"
    assert _stage(result, "evaluate_and_apply_merges").status == "skipped"


def test_empty_grid_failure_preserves_ranking(tmp_path: Path) -> None:
    deps = success_dependencies(tmp_path)

    def empty_grid(selected: object, merging: object, structure: object) -> GridGenerationAudit:
        from pocket_platform.grid.generator import GridBoundingBox
        from pocket_platform.schemas.grid import GridGenerationResult, GridSpecification
        from tests.grid.test_generator import source_pocket

        return GridGenerationAudit(
            result=GridGenerationResult(
                grid_id="empty",
                specification=GridSpecification(spacing_angstrom=1.0),
                source_pocket=source_pocket(),
                points=[],
                grid_artifact=FileArtifact(
                    path=Path("grid/empty.xyz"),
                    artifact_type="xyz",
                    provenance="test",
                ),
            ),
            raw_grid_point_count=1,
            sphere_filtered_count=1,
            hull_filtered_count=1,
            final_point_count=0,
            approximate_volume_angstrom3=0.0,
            bounding_box=GridBoundingBox(
                min_x=0.0,
                max_x=0.0,
                min_y=0.0,
                max_y=0.0,
                min_z=0.0,
                max_z=0.0,
            ),
        )

    deps.generate_grid = empty_grid

    result = AnalysisPipeline(deps).run(request())

    assert _stage(result, "generate_final_grid").status == "failed"
    assert result.state.ranking_result is not None
    assert result.report is None


def _stage(result: object, stage_name: str) -> object:
    return next(stage for stage in result.stages if stage.stage_name == stage_name)
