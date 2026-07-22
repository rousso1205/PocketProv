from __future__ import annotations

from pocket_platform.evaluation.pilot_models import PilotBenchmarkSummary, PilotTargetResult
from pocket_platform.evaluation.pilot_reporting import pilot_summary_markdown


def test_pilot_report_contains_scientific_safety_statements() -> None:
    summary = PilotBenchmarkSummary(
        benchmark_id="pilot",
        target_count=1,
        completed_target_count=1,
        failed_target_count=0,
        protein_class_count=1,
        candidate_count=1,
        baseline_eligible_count=0,
        recall_eligible_count=1,
        mmef_eligible_count=1,
        baseline_strict_count=0,
        recall_strict_count=0,
        mmef_strict_count=0,
        per_target_results=[
            PilotTargetResult(
                target_id="target-1",
                target_class="kinase",
                technical_success=True,
                stage8_status="technical_success_scientific_non_pass",
                evidence_export_status="succeeded",
                stage9c_status="succeeded",
                retrospective_validation_status="not_requested",
                normalized_candidate_count=1,
            )
        ],
        per_class_summaries=[],
        technical_success=True,
        scientific_interpretation_ready=True,
    )

    report = pilot_summary_markdown(summary)

    assert "MMEF has not been promoted" in report
    assert "No ligand coordinates were used in production ranking" in report
    assert "No expected residues were used in production matching" in report
    assert "Ranking scores are not probabilities" in report
