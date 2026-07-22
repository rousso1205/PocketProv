from __future__ import annotations

import inspect

import pocket_platform.evaluation.policy as policy_module
from pocket_platform.evaluation.models import (
    CandidateState,
    PolicyComparison,
    PolicyDecision,
    PolicyName,
    PolicyThresholds,
    RawMatchEvidence,
)
from pocket_platform.evaluation.policy import (
    compare_policies,
    evaluate_baseline_policy,
    evaluate_mmef_policy,
    evaluate_recall_policy,
)


def test_baseline_candidate_passes_all_strict_criteria() -> None:
    decision = evaluate_baseline_policy(evidence(), strict_thresholds())

    assert decision.policy_name == PolicyName.BASELINE_HARD_THRESHOLD
    assert decision.candidate_state == CandidateState.STRICTLY_ACCEPTED
    assert decision.eligible_for_ranking is True
    assert decision.strictly_accepted is True
    assert decision.passed is True
    assert decision.failed_criteria == []


def test_baseline_high_recall_low_jaccard_candidate_fails() -> None:
    decision = evaluate_baseline_policy(
        evidence(unique_recall=1.0, precision=0.32, jaccard=0.151),
        strict_thresholds(),
    )

    assert decision.candidate_state == CandidateState.REJECTED
    assert decision.eligible_for_ranking is False
    assert decision.strictly_accepted is False
    assert decision.passed is False
    assert decision.failed_criteria == ["jaccard_below_threshold"]


def test_recall_driven_high_recall_low_jaccard_candidate_is_rankable() -> None:
    decision = evaluate_recall_policy(
        evidence(unique_recall=1.0, precision=0.05, jaccard=0.151),
        recall_thresholds(),
    )

    assert decision.candidate_state == CandidateState.RANKABLE_GEOMETRIC
    assert decision.eligible_for_ranking is True
    assert decision.strictly_accepted is False
    assert decision.passed is True


def test_mmef_high_recall_moderate_precision_low_jaccard_is_rankable_not_strict() -> None:
    decision = evaluate_mmef_policy(
        evidence(unique_recall=1.0, precision=0.32, jaccard=0.151),
        mmef_thresholds(),
    )

    assert decision.candidate_state == CandidateState.RANKABLE_GEOMETRIC
    assert decision.eligible_for_ranking is True
    assert decision.strictly_accepted is False
    assert decision.passed is True


def test_zero_contact_candidate_fails_all_policies() -> None:
    item = evidence(valid_contact_count=0, unique_recall=0.0, precision=0.0, jaccard=0.0)
    decisions = [
        evaluate_baseline_policy(item, strict_thresholds()),
        evaluate_recall_policy(item, recall_thresholds()),
        evaluate_mmef_policy(item, mmef_thresholds()),
    ]

    assert {decision.candidate_state for decision in decisions} == {CandidateState.NO_CONTACT}
    assert all(decision.passed is False for decision in decisions)
    assert all("insufficient_valid_contacts" in decision.failed_criteria for decision in decisions)


def test_fatal_ambiguity_fails_all_policies() -> None:
    item = evidence(unresolved_fatal_ambiguity=True)
    decisions = [
        evaluate_baseline_policy(item, strict_thresholds()),
        evaluate_recall_policy(item, recall_thresholds()),
        evaluate_mmef_policy(item, mmef_thresholds()),
    ]

    assert all(decision.candidate_state == CandidateState.REJECTED for decision in decisions)
    assert all("fatal_ambiguity" in decision.failed_criteria for decision in decisions)


def test_incomplete_mapping_provenance_fails_when_required() -> None:
    decision = evaluate_mmef_policy(
        evidence(mapping_provenance_complete=False),
        mmef_thresholds(require_mapping_provenance=True),
    )

    assert decision.candidate_state == CandidateState.REJECTED
    assert decision.failed_criteria == ["mapping_provenance_incomplete"]


def test_incomplete_evidence_provenance_fails_when_required() -> None:
    decision = evaluate_mmef_policy(
        evidence(evidence_provenance_complete=False),
        mmef_thresholds(require_evidence_provenance=True),
    )

    assert decision.candidate_state == CandidateState.REJECTED
    assert decision.failed_criteria == ["evidence_provenance_incomplete"]


def test_excessive_contact_distance_fails() -> None:
    decision = evaluate_mmef_policy(
        evidence(maximum_contact_distance=14.0),
        mmef_thresholds(maximum_contact_distance=12.0),
    )

    assert decision.candidate_state == CandidateState.REJECTED
    assert decision.failed_criteria == ["contact_distance_above_threshold"]


def test_missing_required_metric_gives_indeterminate_result() -> None:
    decision = evaluate_mmef_policy(evidence(unique_recall=None), mmef_thresholds())

    assert decision.candidate_state == CandidateState.INDETERMINATE
    assert decision.eligible_for_ranking is False
    assert decision.strictly_accepted is False
    assert decision.failed_criteria == ["unique_recall_missing"]


def test_deterministic_reason_ordering() -> None:
    decision = evaluate_mmef_policy(
        evidence(
            maximum_contact_distance=20.0,
            mapping_provenance_complete=False,
            evidence_provenance_complete=False,
            unresolved_fatal_ambiguity=True,
        ),
        mmef_thresholds(),
    )

    assert decision.failed_criteria == sorted(decision.failed_criteria)
    assert decision.reasons == decision.failed_criteria
    assert [item.criterion for item in decision.decision_trace] == sorted(
        item.criterion for item in decision.decision_trace
    )


def test_inputs_are_not_mutated() -> None:
    item = evidence(existing_match_rejection_reasons=["jaccard_below_threshold"])
    before = item.model_dump()

    decision = evaluate_mmef_policy(item, mmef_thresholds())
    decision.evidence_snapshot.existing_match_rejection_reasons.append("changed")

    assert item.model_dump() == before


def test_policy_comparison_reports_agreement() -> None:
    comparison = compare_policies(
        evidence(unique_recall=1.0, precision=0.9, jaccard=0.9),
        strict_thresholds(),
        recall_thresholds(),
        mmef_thresholds(),
    )

    assert comparison.policies_agree is True
    assert comparison.disagreement_summary == []


def test_policy_comparison_reports_disagreement() -> None:
    comparison = compare_policies(
        evidence(unique_recall=1.0, precision=0.32, jaccard=0.151),
        strict_thresholds(),
        recall_thresholds(),
        mmef_thresholds(),
    )

    assert comparison.policies_agree is False
    assert len(comparison.disagreement_summary) == 3
    assert "baseline_hard_threshold" in comparison.disagreement_summary[0]


def test_gsk3b_style_low_jaccard_example() -> None:
    item = evidence(unique_recall=1.0, precision=0.320, jaccard=0.151)
    comparison = compare_policies(
        item,
        strict_thresholds(),
        recall_thresholds(),
        mmef_thresholds(),
    )

    assert comparison.baseline_decision.passed is False
    assert comparison.baseline_decision.failed_criteria == ["jaccard_below_threshold"]
    assert comparison.recall_decision.eligible_for_ranking is True
    assert comparison.mmef_decision.eligible_for_ranking is True
    assert comparison.mmef_decision.strictly_accepted is False


def test_no_ligand_fields_exist_in_raw_evidence() -> None:
    field_names = set(RawMatchEvidence.model_fields)

    assert not any("ligand" in name for name in field_names)


def test_policy_module_has_no_filesystem_or_network_access_imports() -> None:
    source = inspect.getsource(policy_module)

    assert "open(" not in source
    assert "Path(" not in source
    assert "httpx" not in source
    assert "requests" not in source
    assert "os.environ" not in source
    assert "AppSettings" not in source


def test_json_round_trip() -> None:
    decision = evaluate_mmef_policy(evidence(), mmef_thresholds())
    payload = decision.model_dump_json()

    restored = PolicyDecision.model_validate_json(payload)

    assert restored == decision


def test_policy_comparison_json_round_trip() -> None:
    comparison = compare_policies(
        evidence(),
        strict_thresholds(),
        recall_thresholds(),
        mmef_thresholds(),
    )

    restored = PolicyComparison.model_validate_json(comparison.model_dump_json())

    assert restored == comparison


def evidence(**overrides) -> RawMatchEvidence:
    data = {
        "candidate_id": "pocket1",
        "literature_pocket_id": "literature-pocket-1",
        "matched_unique_residue_count": 8,
        "total_unique_literature_residue_count": 8,
        "candidate_residue_count": 25,
        "valid_contact_count": 8,
        "unique_recall": 1.0,
        "precision": 0.32,
        "jaccard": 0.6,
        "minimum_contact_distance": 0.0,
        "median_contact_distance": 1.2,
        "maximum_contact_distance": 4.0,
        "mapping_provenance_complete": True,
        "evidence_provenance_complete": True,
        "unresolved_fatal_ambiguity": False,
        "chain_ambiguity": False,
        "existing_match_rejection_reasons": [],
    }
    data.update(overrides)
    return RawMatchEvidence(**data)


def strict_thresholds(**overrides) -> PolicyThresholds:
    values = {
        "minimum_unique_recall": 0.75,
        "minimum_precision": 0.20,
        "minimum_jaccard": 0.50,
        "maximum_contact_distance": 12.0,
        "minimum_valid_contact_count": 1,
    }
    values.update(overrides)
    return thresholds(**values)


def recall_thresholds(**overrides) -> PolicyThresholds:
    values = {
        "minimum_unique_recall": 0.75,
        "minimum_precision": 0.0,
        "minimum_jaccard": 0.50,
        "maximum_contact_distance": 12.0,
        "minimum_valid_contact_count": 1,
    }
    values.update(overrides)
    return thresholds(**values)


def mmef_thresholds(**overrides) -> PolicyThresholds:
    values = {
        "minimum_unique_recall": 0.75,
        "minimum_precision": 0.20,
        "minimum_jaccard": 0.50,
        "maximum_contact_distance": 12.0,
        "minimum_valid_contact_count": 1,
    }
    values.update(overrides)
    return thresholds(**values)


def thresholds(**values) -> PolicyThresholds:
    defaults = {
        "minimum_unique_recall": 0.75,
        "minimum_precision": 0.20,
        "minimum_jaccard": 0.50,
        "maximum_contact_distance": 12.0,
        "minimum_valid_contact_count": 1,
        "require_mapping_provenance": True,
        "require_evidence_provenance": True,
        "reject_fatal_ambiguity": True,
    }
    defaults.update(values)
    return PolicyThresholds(**defaults)
