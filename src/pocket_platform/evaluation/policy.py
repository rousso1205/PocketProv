"""Pure benchmark policy evaluators for matching-admission experiments."""

from __future__ import annotations

from collections.abc import Iterable

from pocket_platform.evaluation.models import (
    CandidateState,
    DecisionTrace,
    PolicyComparison,
    PolicyDecision,
    PolicyName,
    PolicyThresholds,
    RawMatchEvidence,
)


def evaluate_baseline_policy(
    evidence: RawMatchEvidence,
    thresholds: PolicyThresholds,
) -> PolicyDecision:
    """Evaluate Baseline Hard-Threshold Admission for one candidate."""

    trace: list[DecisionTrace] = []
    missing = _missing_required_metrics(evidence, ("unique_recall", "precision", "jaccard"))
    if missing:
        return _indeterminate_decision(PolicyName.BASELINE_HARD_THRESHOLD, evidence, missing)

    failures = _shared_failures(evidence, thresholds, trace)
    _minimum_threshold(
        failures,
        trace,
        criterion="unique_recall",
        observed=evidence.unique_recall,
        threshold=thresholds.minimum_unique_recall,
        failure="recall_below_threshold",
    )
    _minimum_threshold(
        failures,
        trace,
        criterion="precision",
        observed=evidence.precision,
        threshold=thresholds.minimum_precision,
        failure="precision_below_threshold",
    )
    _minimum_threshold(
        failures,
        trace,
        criterion="jaccard",
        observed=evidence.jaccard,
        threshold=thresholds.minimum_jaccard,
        failure="jaccard_below_threshold",
    )
    _maximum_threshold(
        failures,
        trace,
        criterion="maximum_contact_distance",
        observed=evidence.maximum_contact_distance,
        threshold=thresholds.maximum_contact_distance,
        failure="contact_distance_above_threshold",
    )
    failures = _stable_unique(failures)
    passed = not failures
    return _decision(
        policy_name=PolicyName.BASELINE_HARD_THRESHOLD,
        evidence=evidence,
        state=CandidateState.STRICTLY_ACCEPTED if passed else _failure_state(evidence),
        eligible=passed,
        strict=passed,
        passed=passed,
        failures=failures,
        trace=trace,
    )


def evaluate_recall_policy(
    evidence: RawMatchEvidence,
    thresholds: PolicyThresholds,
) -> PolicyDecision:
    """Evaluate Recall-Driven Eligibility for one candidate."""

    trace: list[DecisionTrace] = []
    missing = _missing_required_metrics(evidence, ("unique_recall",))
    if missing:
        return _indeterminate_decision(PolicyName.RECALL_DRIVEN, evidence, missing)

    failures = _contact_and_governance_failures(evidence, thresholds, trace)
    _minimum_threshold(
        failures,
        trace,
        criterion="unique_recall",
        observed=evidence.unique_recall,
        threshold=thresholds.minimum_unique_recall,
        failure="recall_below_threshold",
    )
    failures = _stable_unique(failures)
    eligible = not failures
    strict = _strict_overlap_passes(evidence, thresholds, trace)
    state = _eligible_state(evidence=evidence, eligible=eligible, strict=strict)
    return _decision(
        policy_name=PolicyName.RECALL_DRIVEN,
        evidence=evidence,
        state=state,
        eligible=eligible,
        strict=eligible and strict,
        passed=eligible,
        failures=failures,
        trace=trace,
    )


def evaluate_mmef_policy(
    evidence: RawMatchEvidence,
    thresholds: PolicyThresholds,
) -> PolicyDecision:
    """Evaluate Multi-Metric Eligibility Framework for one candidate."""

    trace: list[DecisionTrace] = []
    missing = _missing_required_metrics(evidence, ("unique_recall", "precision"))
    if missing:
        return _indeterminate_decision(PolicyName.MMEF, evidence, missing)

    failures = _shared_failures(evidence, thresholds, trace)
    _minimum_threshold(
        failures,
        trace,
        criterion="unique_recall",
        observed=evidence.unique_recall,
        threshold=thresholds.minimum_unique_recall,
        failure="recall_below_threshold",
    )
    _minimum_threshold(
        failures,
        trace,
        criterion="precision",
        observed=evidence.precision,
        threshold=thresholds.minimum_precision,
        failure="precision_below_threshold",
    )
    _maximum_threshold(
        failures,
        trace,
        criterion="maximum_contact_distance",
        observed=evidence.maximum_contact_distance,
        threshold=thresholds.maximum_contact_distance,
        failure="contact_distance_above_threshold",
    )
    failures = _stable_unique(failures)
    eligible = not failures
    strict = _strict_overlap_passes(evidence, thresholds, trace)
    state = _eligible_state(evidence=evidence, eligible=eligible, strict=strict)
    return _decision(
        policy_name=PolicyName.MMEF,
        evidence=evidence,
        state=state,
        eligible=eligible,
        strict=eligible and strict,
        passed=eligible,
        failures=failures,
        trace=trace,
    )


def compare_policies(
    evidence: RawMatchEvidence,
    baseline_thresholds: PolicyThresholds,
    recall_thresholds: PolicyThresholds,
    mmef_thresholds: PolicyThresholds,
) -> PolicyComparison:
    """Compare all benchmark policies for one candidate."""

    baseline = evaluate_baseline_policy(evidence, baseline_thresholds)
    recall = evaluate_recall_policy(evidence, recall_thresholds)
    mmef = evaluate_mmef_policy(evidence, mmef_thresholds)
    signatures = {
        _decision_signature(baseline),
        _decision_signature(recall),
        _decision_signature(mmef),
    }
    policies_agree = len(signatures) == 1
    return PolicyComparison(
        candidate_id=evidence.candidate_id,
        baseline_decision=baseline,
        recall_decision=recall,
        mmef_decision=mmef,
        policies_agree=policies_agree,
        disagreement_summary=(
            [] if policies_agree else _disagreement_summary(baseline, recall, mmef)
        ),
    )


def _shared_failures(
    evidence: RawMatchEvidence,
    thresholds: PolicyThresholds,
    trace: list[DecisionTrace],
) -> list[str]:
    failures = _contact_and_governance_failures(evidence, thresholds, trace)
    _maximum_threshold(
        failures,
        trace,
        criterion="maximum_contact_distance",
        observed=evidence.maximum_contact_distance,
        threshold=thresholds.maximum_contact_distance,
        failure="contact_distance_above_threshold",
    )
    return failures


def _contact_and_governance_failures(
    evidence: RawMatchEvidence,
    thresholds: PolicyThresholds,
    trace: list[DecisionTrace],
) -> list[str]:
    failures: list[str] = []
    _minimum_count(
        failures,
        trace,
        criterion="valid_contact_count",
        observed=evidence.valid_contact_count,
        threshold=thresholds.minimum_valid_contact_count,
        failure="insufficient_valid_contacts",
    )
    _boolean_requirement(
        failures,
        trace,
        criterion="mapping_provenance_complete",
        observed=evidence.mapping_provenance_complete,
        required=thresholds.require_mapping_provenance,
        failure="mapping_provenance_incomplete",
    )
    _boolean_requirement(
        failures,
        trace,
        criterion="evidence_provenance_complete",
        observed=evidence.evidence_provenance_complete,
        required=thresholds.require_evidence_provenance,
        failure="evidence_provenance_incomplete",
    )
    if thresholds.reject_fatal_ambiguity:
        passed = not evidence.unresolved_fatal_ambiguity
        trace.append(
            DecisionTrace(
                criterion="unresolved_fatal_ambiguity",
                observed_value=evidence.unresolved_fatal_ambiguity,
                required_condition="is false",
                passed=passed,
                explanation=(
                    "fatal ambiguity is absent"
                    if passed
                    else "fatal ambiguity prevents benchmark admission"
                ),
            )
        )
        if not passed:
            failures.append("fatal_ambiguity")
    return failures


def _strict_overlap_passes(
    evidence: RawMatchEvidence,
    thresholds: PolicyThresholds,
    trace: list[DecisionTrace],
) -> bool:
    failures: list[str] = []
    if evidence.jaccard is None:
        trace.append(
            DecisionTrace(
                criterion="jaccard",
                observed_value=None,
                required_condition=f">= {thresholds.minimum_jaccard:g}",
                passed=False,
                explanation="Jaccard is missing for strict acceptance",
            )
        )
        return False
    _minimum_threshold(
        failures,
        trace,
        criterion="jaccard",
        observed=evidence.jaccard,
        threshold=thresholds.minimum_jaccard,
        failure="jaccard_below_threshold",
    )
    return not failures


def _missing_required_metrics(
    evidence: RawMatchEvidence,
    names: Iterable[str],
) -> list[str]:
    return sorted(name for name in names if getattr(evidence, name) is None)


def _indeterminate_decision(
    policy_name: PolicyName,
    evidence: RawMatchEvidence,
    missing: list[str],
) -> PolicyDecision:
    failures = [f"{name}_missing" for name in missing]
    trace = [
        DecisionTrace(
            criterion=name,
            observed_value=None,
            required_condition="present",
            passed=False,
            explanation=f"{name} is required for {policy_name.value} evaluation",
        )
        for name in missing
    ]
    return _decision(
        policy_name=policy_name,
        evidence=evidence,
        state=CandidateState.INDETERMINATE,
        eligible=False,
        strict=False,
        passed=False,
        failures=failures,
        trace=trace,
    )


def _minimum_count(
    failures: list[str],
    trace: list[DecisionTrace],
    *,
    criterion: str,
    observed: int,
    threshold: int,
    failure: str,
) -> None:
    passed = observed >= threshold
    trace.append(
        DecisionTrace(
            criterion=criterion,
            observed_value=observed,
            required_condition=f">= {threshold}",
            passed=passed,
            explanation=f"{criterion} {'passed' if passed else 'failed'} minimum count",
        )
    )
    if not passed:
        failures.append(failure)


def _minimum_threshold(
    failures: list[str],
    trace: list[DecisionTrace],
    *,
    criterion: str,
    observed: float | None,
    threshold: float,
    failure: str,
) -> None:
    passed = observed is not None and observed >= threshold
    trace.append(
        DecisionTrace(
            criterion=criterion,
            observed_value=observed,
            required_condition=f">= {threshold:g}",
            passed=passed,
            explanation=f"{criterion} {'passed' if passed else 'failed'} minimum threshold",
        )
    )
    if not passed:
        failures.append(failure)


def _maximum_threshold(
    failures: list[str],
    trace: list[DecisionTrace],
    *,
    criterion: str,
    observed: float | None,
    threshold: float,
    failure: str,
) -> None:
    passed = observed is not None and observed <= threshold
    trace.append(
        DecisionTrace(
            criterion=criterion,
            observed_value=observed,
            required_condition=f"<= {threshold:g}",
            passed=passed,
            explanation=f"{criterion} {'passed' if passed else 'failed'} maximum threshold",
        )
    )
    if not passed:
        failures.append(failure)


def _boolean_requirement(
    failures: list[str],
    trace: list[DecisionTrace],
    *,
    criterion: str,
    observed: bool,
    required: bool,
    failure: str,
) -> None:
    passed = True if not required else observed
    trace.append(
        DecisionTrace(
            criterion=criterion,
            observed_value=observed,
            required_condition="true" if required else "not required",
            passed=passed,
            explanation=f"{criterion} {'satisfied' if passed else 'not satisfied'}",
        )
    )
    if not passed:
        failures.append(failure)


def _eligible_state(
    *,
    evidence: RawMatchEvidence,
    eligible: bool,
    strict: bool,
) -> CandidateState:
    if strict and eligible:
        return CandidateState.STRICTLY_ACCEPTED
    if eligible:
        return CandidateState.RANKABLE_GEOMETRIC
    return _failure_state(evidence)


def _failure_state(evidence: RawMatchEvidence) -> CandidateState:
    if evidence.valid_contact_count == 0:
        return CandidateState.NO_CONTACT
    return CandidateState.REJECTED


def _decision(
    *,
    policy_name: PolicyName,
    evidence: RawMatchEvidence,
    state: CandidateState,
    eligible: bool,
    strict: bool,
    passed: bool,
    failures: list[str],
    trace: list[DecisionTrace],
) -> PolicyDecision:
    ordered_failures = _stable_unique(failures)
    return PolicyDecision(
        policy_name=policy_name,
        candidate_id=evidence.candidate_id,
        candidate_state=state,
        eligible_for_ranking=eligible,
        strictly_accepted=strict,
        passed=passed,
        reasons=ordered_failures,
        failed_criteria=ordered_failures,
        evidence_snapshot=evidence.model_copy(deep=True),
        decision_trace=sorted(trace, key=lambda item: item.criterion),
    )


def _stable_unique(values: Iterable[str]) -> list[str]:
    return sorted(set(values))


def _decision_signature(decision: PolicyDecision) -> tuple[CandidateState, bool, bool, bool]:
    return (
        decision.candidate_state,
        decision.eligible_for_ranking,
        decision.strictly_accepted,
        decision.passed,
    )


def _disagreement_summary(*decisions: PolicyDecision) -> list[str]:
    return [
        (
            f"{decision.policy_name.value}: state={decision.candidate_state.value}, "
            f"eligible={decision.eligible_for_ranking}, "
            f"strict={decision.strictly_accepted}, passed={decision.passed}"
        )
        for decision in sorted(decisions, key=lambda item: item.policy_name.value)
    ]
