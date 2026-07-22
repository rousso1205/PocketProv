from __future__ import annotations

import json
from pathlib import Path

import pytest

from pocket_platform.evaluation.benchmark_models import NORMALIZED_EVIDENCE_SCHEMA_VERSION
from pocket_platform.evaluation.stage8_evidence_export import (
    Stage8EvidenceExportError,
    export_stage8_normalized_evidence,
)

FIXTURE_DIR = Path("tests/fixtures/evaluation/stage9d")


def test_frozen_stage8_evidence_export(tmp_path: Path) -> None:
    target = target_definition()

    result = export_stage8_normalized_evidence(
        stage8_output_directory=FIXTURE_DIR / "stage8_good",
        target=target,
        output_path=tmp_path / "normalized_evidence.json",
    )

    payload = json.loads((tmp_path / "normalized_evidence.json").read_text(encoding="utf-8"))
    assert result.normalized_candidate_count == 2
    assert payload["schema_version"] == NORMALIZED_EVIDENCE_SCHEMA_VERSION
    assert payload["target"]["target_id"] == "target-kinase"
    assert [item["candidate_id"] for item in payload["candidates"]] == ["pocket1", "pocket81"]
    assert payload["candidates"][1]["existing_match_rejection_reasons"] == [
        "jaccard_below_threshold"
    ]


def test_missing_stage8_field_fails_without_metric_recomputation(tmp_path: Path) -> None:
    with pytest.raises(Stage8EvidenceExportError, match="matched_literature_residue_count"):
        export_stage8_normalized_evidence(
            stage8_output_directory=FIXTURE_DIR / "stage8_missing_field",
            target=target_definition(),
            output_path=tmp_path / "normalized_evidence.json",
        )


def test_stage8_technical_failure_fails_export(tmp_path: Path) -> None:
    with pytest.raises(Stage8EvidenceExportError, match="technical_success"):
        export_stage8_normalized_evidence(
            stage8_output_directory=FIXTURE_DIR / "stage8_technical_failure",
            target=target_definition(),
            output_path=tmp_path / "normalized_evidence.json",
        )


def test_export_has_no_ligand_fields(tmp_path: Path) -> None:
    export_stage8_normalized_evidence(
        stage8_output_directory=FIXTURE_DIR / "stage8_good",
        target=target_definition(),
        output_path=tmp_path / "normalized_evidence.json",
    )

    serialized = (tmp_path / "normalized_evidence.json").read_text(encoding="utf-8").lower()

    assert "ligand" not in serialized


def target_definition():
    from pocket_platform.evaluation.pilot_models import PilotTargetDefinition

    return PilotTargetDefinition(
        target_id="target-kinase",
        target_name="Fixture kinase",
        gene_symbol="TST1",
        target_class="kinase",
        structure_path=Path("structure.pdb"),
        article_path=Path("article.pdf"),
        stage8_output_path=Path("stage8_good"),
    )
