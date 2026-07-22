from __future__ import annotations

import json
from pathlib import Path

import pytest

from pocket_platform.evaluation.benchmark_models import BenchmarkRunManifest
from pocket_platform.evaluation.evidence_adapter import (
    EvidenceAdaptationError,
    UnsupportedEvidenceFormatError,
    adapt_target_evidence,
    load_normalized_evidence,
)

FIXTURE_DIR = Path("tests/fixtures/evaluation/stage9c")


def test_normalized_schema_version_validation() -> None:
    with pytest.raises(UnsupportedEvidenceFormatError, match="unsupported evidence schema_version"):
        load_normalized_evidence(FIXTURE_DIR / "unknown_version.json")


def test_normalized_evidence_adaptation_preserves_fields_without_recomputing() -> None:
    document = load_normalized_evidence(FIXTURE_DIR / "high_low.json")
    evidence = adapt_target_evidence(document)[0]

    assert evidence.candidate_id == "pocket81"
    assert evidence.literature_pocket_id == "lit-pocket-1"
    assert evidence.matched_unique_residue_count == 8
    assert evidence.total_unique_literature_residue_count == 8
    assert evidence.candidate_residue_count == 25
    assert evidence.valid_contact_count == 8
    assert evidence.unique_recall == 1.0
    assert evidence.precision == 0.32
    assert evidence.jaccard == 0.151
    assert evidence.maximum_contact_distance == 4.0
    assert evidence.chain_ambiguity is True
    assert evidence.existing_match_rejection_reasons == ["jaccard_below_threshold"]


def test_missing_field_failure_is_explicit() -> None:
    document = load_normalized_evidence(FIXTURE_DIR / "invalid_shape.json")

    with pytest.raises(EvidenceAdaptationError, match="candidate evidence validation failed"):
        adapt_target_evidence(document)


def test_deterministic_candidate_ordering() -> None:
    document = load_normalized_evidence(FIXTURE_DIR / "mixed.json")
    evidence = adapt_target_evidence(document)

    assert [item.candidate_id for item in evidence] == ["pocket-a", "pocket-z"]


def test_manifest_requires_relative_paths() -> None:
    payload = manifest_payload()
    payload["targets"][0]["evidence_path"] = "nested/evidence.json"

    manifest = BenchmarkRunManifest.model_validate(payload)

    assert manifest.targets[0].evidence_path.as_posix() == "nested/evidence.json"


def test_manifest_rejects_absolute_paths(tmp_path: Path) -> None:
    payload = manifest_payload()
    payload["targets"][0]["evidence_path"] = str(tmp_path / "evidence.json")

    with pytest.raises(ValueError, match="evidence_path must be relative"):
        BenchmarkRunManifest.model_validate(payload)


def test_manifest_rejects_parent_traversal() -> None:
    payload = manifest_payload()
    payload["targets"][0]["evidence_path"] = "../evidence.json"

    with pytest.raises(ValueError, match="parent traversal"):
        BenchmarkRunManifest.model_validate(payload)


def test_no_ligand_fields_in_fixture_evidence() -> None:
    payload = json.loads((FIXTURE_DIR / "high_low.json").read_text(encoding="utf-8"))
    serialized = json.dumps(payload)

    assert "ligand" not in serialized.lower()


def manifest_payload() -> dict:
    return {
        "benchmark_id": "fixture-benchmark",
        "targets": [
            {
                "target_id": "target-1",
                "target_name": "Target",
                "target_class": "kinase",
                "evidence_path": "high_low.json",
                "benchmark_split": "pilot",
            }
        ],
        "baseline_thresholds": threshold_payload(),
        "recall_thresholds": threshold_payload(minimum_precision=0.0),
        "mmef_thresholds": threshold_payload(),
        "output_root": "results",
        "metadata": {},
    }


def threshold_payload(**overrides) -> dict:
    payload = {
        "minimum_unique_recall": 0.75,
        "minimum_precision": 0.2,
        "minimum_jaccard": 0.5,
        "maximum_contact_distance": 12.0,
        "minimum_valid_contact_count": 1,
        "require_mapping_provenance": True,
        "require_evidence_provenance": True,
        "reject_fatal_ambiguity": True,
    }
    payload.update(overrides)
    return payload
