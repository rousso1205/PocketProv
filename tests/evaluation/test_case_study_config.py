from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from pocket_platform.validation.case_study_config import (
    GSK3B_8VME_CASE_STUDY_ID,
    GSK3B_8VME_ROOT,
    PublicationCaseStudyConfig,
    gsk3b_8vme_case_study_config,
)

PERSISTED_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def test_gsk3b_8vme_is_distinct_from_frozen_alzheimers_gsk3b() -> None:
    config = gsk3b_8vme_case_study_config()

    assert config.case_study_id == GSK3B_8VME_CASE_STUDY_ID
    assert config.target_config.target_id == "gsk3b-8vme"
    assert config.case_study_root == GSK3B_8VME_ROOT
    assert config.case_study_root != "data/benchmark/alzheimers-8/targets/gsk3b"
    assert "data/benchmark/alzheimers-8" not in config.to_json_text()


def test_requested_pdb_is_8vme() -> None:
    config = gsk3b_8vme_case_study_config()

    assert config.requested_pdb == "8VME"
    assert config.structure_path == "input/8VME.pdb"


def test_publication_output_root_is_isolated() -> None:
    config = gsk3b_8vme_case_study_config()

    assert config.input_directory == "input"
    assert config.stage8_output_directory == "stage8"
    assert config.validation_directory == "validation"
    assert config.figures_directory == "figures"
    assert config.case_study_root.startswith("data/publication/case_studies/")


def test_multiple_literature_pdfs_can_be_configured() -> None:
    config = gsk3b_8vme_case_study_config()

    assert len(config.literature_pdf_paths) == 4
    assert all(path.endswith(".pdf") for path in config.literature_pdf_paths)


def test_expected_residues_are_not_production_inputs() -> None:
    config = gsk3b_8vme_case_study_config()

    assert config.target_config.expected_residues == ()
    assert config.production_expected_residues_policy == "not_configured"
    assert config.validation_metadata_policy == "post_hoc_only"


def test_persisted_publication_config_contains_no_absolute_paths() -> None:
    payload = PERSISTED_CONFIG.read_text(encoding="utf-8")
    config = PublicationCaseStudyConfig.model_validate(json.loads(payload))

    assert config.case_study_id == "gsk3b-8vme"
    assert ":\\" not in payload
    assert ":/" not in payload
    assert not payload.startswith("/")


def test_persisted_config_matches_helper_contract() -> None:
    persisted = PublicationCaseStudyConfig.model_validate(
        json.loads(PERSISTED_CONFIG.read_text(encoding="utf-8"))
    )
    expected = gsk3b_8vme_case_study_config()

    assert persisted == expected


def test_absolute_paths_are_rejected() -> None:
    config = gsk3b_8vme_case_study_config().model_dump(mode="json")
    config["structure_path"] = "C:/Users/ROUSSO/8VME.pdb"

    with pytest.raises(ValidationError, match="path value must be relative"):
        PublicationCaseStudyConfig.model_validate(config)


def test_frozen_stage8_file_is_not_touched_by_config_loading() -> None:
    frozen_metrics = Path(
        "data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_metrics.json"
    )
    before = frozen_metrics.read_text(encoding="utf-8")

    PublicationCaseStudyConfig.model_validate(json.loads(PERSISTED_CONFIG.read_text("utf-8")))

    assert frozen_metrics.read_text(encoding="utf-8") == before
