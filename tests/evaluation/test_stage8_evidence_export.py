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
    assert payload["candidates"][0]["real_literature_pocket_id"] == "lit-pocket-1"
    assert payload["candidates"][0]["placeholder_literature_pocket_id"] is None


def test_nested_literature_pocket_id_is_preserved(tmp_path: Path) -> None:
    stage8_dir = write_stage8_fixture(
        tmp_path,
        [
            audit(
                candidate_id="pocket2",
                literature_pocket={"literature_pocket_id": "nested-lit-pocket"},
            )
        ],
    )

    result = export_stage8_normalized_evidence(
        stage8_output_directory=stage8_dir,
        target=target_definition(),
        output_path=tmp_path / "normalized_evidence.json",
    )

    payload = json.loads((tmp_path / "normalized_evidence.json").read_text(encoding="utf-8"))
    candidate = payload["candidates"][0]

    assert result.warnings == ["stage8_scientific_non_pass_with_usable_evidence"]
    assert candidate["literature_pocket_id"] == "nested-lit-pocket"
    assert candidate["real_literature_pocket_id"] == "nested-lit-pocket"
    assert candidate["placeholder_literature_pocket_id"] is None


def test_missing_literature_pocket_id_uses_deterministic_placeholder(
    tmp_path: Path,
) -> None:
    stage8_dir = write_stage8_fixture(
        tmp_path,
        [
            audit(
                candidate_id="pocket2",
                literature_pocket=None,
                candidate_residue_count=None,
                valid_contact_count=None,
                contacts=[{"minimum_distance_angstrom": 0.5}],
                candidate_residues=[{"residue_number": 1}, {"residue_number": 2}],
            )
        ],
    )

    result = export_stage8_normalized_evidence(
        stage8_output_directory=stage8_dir,
        target=target_definition(),
        output_path=tmp_path / "normalized_evidence.json",
    )

    payload = json.loads((tmp_path / "normalized_evidence.json").read_text(encoding="utf-8"))
    candidate = payload["candidates"][0]

    assert "missing_literature_pocket_id_placeholder_used" in result.warnings
    assert candidate["literature_pocket_id"] == "unknown_literature_pocket:target-kinase"
    assert candidate["real_literature_pocket_id"] is None
    assert candidate["placeholder_literature_pocket_id"] == (
        "unknown_literature_pocket:target-kinase"
    )
    assert candidate["candidate_residue_count"] == 2
    assert candidate["valid_contact_count"] == 1
    assert candidate["unique_recall"] == 1.0
    assert candidate["precision"] == 0.32
    assert candidate["jaccard"] == 0.151


def test_missing_candidate_id_still_fails(tmp_path: Path) -> None:
    stage8_dir = write_stage8_fixture(tmp_path, [audit(candidate_id=None)])

    with pytest.raises(Stage8EvidenceExportError, match="candidate_id"):
        export_stage8_normalized_evidence(
            stage8_output_directory=stage8_dir,
            target=target_definition(),
            output_path=tmp_path / "normalized_evidence.json",
        )


def test_missing_metrics_still_fails(tmp_path: Path) -> None:
    item = audit(candidate_id="pocket2")
    del item["match_result"]["metrics"]
    stage8_dir = write_stage8_fixture(tmp_path, [item])

    with pytest.raises(Stage8EvidenceExportError, match="metrics"):
        export_stage8_normalized_evidence(
            stage8_output_directory=stage8_dir,
            target=target_definition(),
            output_path=tmp_path / "normalized_evidence.json",
        )


def test_frozen_stage8_style_missing_pocket_id_exports_successfully(tmp_path: Path) -> None:
    stage8_dir = write_stage8_fixture(
        tmp_path,
        [
            audit(
                candidate_id="pocket81",
                literature_pocket=None,
                candidate_residue_count=None,
                valid_contact_count=None,
                contacts=[{"minimum_distance_angstrom": 0.0}],
                candidate_residues=[{"residue_number": 1}],
                audit_distances=True,
                audit_provenance=True,
            )
        ],
    )

    result = export_stage8_normalized_evidence(
        stage8_output_directory=stage8_dir,
        target=target_definition(),
        output_path=tmp_path / "normalized_evidence.json",
    )

    payload = json.loads((tmp_path / "normalized_evidence.json").read_text(encoding="utf-8"))
    candidate = payload["candidates"][0]

    assert result.normalized_candidate_count == 1
    assert "missing_literature_pocket_id_placeholder_used" in result.warnings
    assert candidate["mapping_provenance_complete"] is True
    assert candidate["evidence_provenance_complete"] is True
    assert candidate["minimum_contact_distance"] is None
    assert candidate["median_contact_distance"] == 1.2
    assert candidate["maximum_contact_distance"] == 4.0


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


def write_stage8_fixture(
    tmp_path: Path,
    match_audits: list[dict],
    *,
    technical_success: bool = True,
) -> Path:
    stage8_dir = tmp_path / "stage8"
    stage8_dir.mkdir()
    (stage8_dir / "stage8_metrics.json").write_text(
        json.dumps(
            {
                "technical_success": technical_success,
                "scientific_validation_passed": False,
                "stage_passed": False,
                "fpocket_candidate_count": len(match_audits),
            }
        ),
        encoding="utf-8",
    )
    (stage8_dir / "pipeline_state.json").write_text(
        json.dumps({"match_audits": match_audits}),
        encoding="utf-8",
    )
    return stage8_dir


def audit(
    *,
    candidate_id: str | None,
    literature_pocket: dict | None = None,
    candidate_residue_count: int | None = 25,
    valid_contact_count: int | None = 8,
    contacts: list[dict] | None = None,
    candidate_residues: list[dict] | None = None,
    audit_distances: bool = False,
    audit_provenance: bool = False,
) -> dict:
    metrics = {
        "candidate_precision": 0.32,
        "jaccard_similarity": 0.151,
        "literature_recall": 1.0,
        "literature_residue_denominator": 8,
        "matched_literature_residue_count": 8,
    }
    if candidate_residue_count is not None:
        metrics["candidate_residue_count"] = candidate_residue_count
    if valid_contact_count is not None:
        metrics["valid_contact_count"] = valid_contact_count
    if not audit_distances:
        metrics.update(
            {
                "maximum_residue_to_pocket_distance": 4.0,
                "median_residue_to_pocket_distance": 1.2,
                "minimum_residue_to_pocket_distance": 0.0,
            }
        )
    if not audit_provenance:
        metrics.update(
            {
                "chain_ambiguity": False,
                "evidence_provenance_complete": True,
                "mapping_provenance_complete": True,
                "unresolved_fatal_ambiguity": False,
            }
        )
    item = {
        "accepted": False,
        "match_result": {
            "contacts": contacts if contacts is not None else [{}] * 8,
            "fpocket_candidate": {
                "candidate_id": candidate_id,
                "residues": candidate_residues or [],
            },
            "metrics": metrics,
        },
        "rejection_reason": "jaccard_below_threshold",
    }
    if literature_pocket is not None:
        item["match_result"]["literature_pocket"] = literature_pocket
    if audit_distances:
        item["median_residue_to_pocket_distance_angstrom"] = 1.2
        item["maximum_residue_to_pocket_distance_angstrom"] = 4.0
    if audit_provenance:
        item["mapping_quality"] = 0.5
        item["evidence_completeness"] = 1.0
    return item
