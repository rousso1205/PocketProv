from pathlib import Path

import pytest
from pydantic import ValidationError

from pocket_platform.config import (
    AppSettings,
    FpocketSettings,
    GridSettings,
    GrobidSettings,
    PocketMatchingSettings,
    RankingSettings,
    SequenceMappingSettings,
)


def test_defaults_are_target_independent_and_scientifically_conservative() -> None:
    settings = AppSettings(_env_file=None)

    assert settings.file_inputs.allowed_structure_extensions == (".pdb", ".cif", ".mmcif")
    assert settings.grobid.base_url == "http://localhost:8070"
    assert settings.llm.json_response_mode is True
    assert settings.fpocket.runner_mode == "native"
    assert settings.fpocket.docker_image == "fpocket/fpocket:4.2.3"
    assert settings.fpocket.docker_work_directory == "/workdir"
    assert settings.fpocket.retain_raw_output is True
    assert settings.grid.grid_spacing_angstrom == 1.5
    assert settings.ranking.missing_descriptor_policy == "leave_missing"


def test_nested_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POCKET_PLATFORM__GRID__GRID_SPACING_ANGSTROM", "2.0")
    monkeypatch.setenv("POCKET_PLATFORM__FPOCKET__EXECUTABLE_PATH", "C:/tools/fpocket.exe")
    monkeypatch.setenv("POCKET_PLATFORM__LLM__MAXIMUM_ARTICLE_CHARACTERS", "12345")
    monkeypatch.setenv("POCKET_PLATFORM__GROBID__RETRY_COUNT", "0")
    monkeypatch.setenv("POCKET_PLATFORM__FPOCKET__RUNNER_MODE", "docker")
    monkeypatch.setenv("POCKET_PLATFORM__FPOCKET__DOCKER_IMAGE", "local/fpocket:test")

    settings = AppSettings(_env_file=None)

    assert settings.grid.grid_spacing_angstrom == 2.0
    assert settings.fpocket.executable_path == Path("C:/tools/fpocket.exe")
    assert settings.fpocket.runner_mode == "docker"
    assert settings.fpocket.docker_image == "local/fpocket:test"
    assert settings.llm.maximum_article_characters == 12345
    assert settings.grobid.retry_count == 0


def test_invalid_numeric_thresholds_are_rejected() -> None:
    with pytest.raises(ValidationError):
        GridSettings(grid_spacing_angstrom=0)

    with pytest.raises(ValidationError):
        SequenceMappingSettings(minimum_sequence_identity=1.1)

    with pytest.raises(ValidationError):
        PocketMatchingSettings(residue_contact_fraction=-0.1)

    with pytest.raises(ValidationError):
        FpocketSettings(docker_work_directory="workdir")

    with pytest.raises(ValidationError):
        FpocketSettings(docker_work_directory="C:\\workdir")


def test_ranking_weights_must_be_non_negative_and_sum_to_one() -> None:
    valid = RankingSettings(
        literature_recall_weight=1.0,
        candidate_precision_weight=0.0,
        jaccard_similarity_weight=0.0,
        mapping_quality_weight=0.0,
        evidence_completeness_weight=0.0,
        fpocket_score_weight=0.0,
        druggability_score_weight=0.0,
    )

    assert valid.weights()["literature_recall"] == 1.0

    with pytest.raises(ValidationError):
        RankingSettings(literature_recall_weight=-0.1)

    with pytest.raises(ValidationError):
        RankingSettings(literature_recall_weight=0.31)


def test_path_handling_uses_pathlib() -> None:
    fpocket = FpocketSettings(
        executable_path="C:/tools/fpocket.exe",
        docker_executable_path="C:/Program Files/Docker/Docker/resources/bin/docker.exe",
    )
    settings = AppSettings(
        _env_file=None,
        file_inputs={"job_root_directory": "analysis-runs"},
    )

    assert isinstance(fpocket.executable_path, Path)
    assert isinstance(fpocket.docker_executable_path, Path)
    assert fpocket.executable_path == Path("C:/tools/fpocket.exe")
    assert settings.file_inputs.job_root_directory == Path("analysis-runs")


def test_zero_values_are_allowed_where_scientifically_meaningful() -> None:
    grobid = GrobidSettings(retry_count=0)
    grid = GridSettings(clash_tolerance_angstrom=0.0)
    ranking = RankingSettings(
        literature_recall_weight=0.0,
        candidate_precision_weight=0.0,
        jaccard_similarity_weight=1.0,
        mapping_quality_weight=0.0,
        evidence_completeness_weight=0.0,
        fpocket_score_weight=0.0,
        druggability_score_weight=0.0,
    )

    assert grobid.retry_count == 0
    assert grid.clash_tolerance_angstrom == 0.0
    assert ranking.weights()["jaccard_similarity"] == 1.0


def test_boundary_values_for_unit_interval_thresholds() -> None:
    low = SequenceMappingSettings(
        minimum_sequence_identity=0.0,
        minimum_sequence_coverage=0.0,
        maximum_equivalent_chain_score_difference=0.0,
    )
    high = SequenceMappingSettings(
        minimum_sequence_identity=1.0,
        minimum_sequence_coverage=1.0,
        maximum_equivalent_chain_score_difference=1.0,
    )

    assert low.minimum_sequence_identity == 0.0
    assert high.minimum_sequence_coverage == 1.0


def test_missing_descriptor_policy_cannot_enable_positive_fallback() -> None:
    with pytest.raises(ValidationError):
        RankingSettings(missing_descriptor_policy="positive_fallback")
