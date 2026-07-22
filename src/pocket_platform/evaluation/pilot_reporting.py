"""Markdown reporting for Stage 9d pilot benchmarks."""

from __future__ import annotations

from pocket_platform.evaluation.pilot_models import PilotBenchmarkSummary


def pilot_summary_markdown(summary: PilotBenchmarkSummary) -> str:
    """Render a concise Stage 9d benchmark-only Markdown report."""

    lines = [
        "# Stage 9d Pilot Multi-Protein Benchmark",
        "",
        "## Pilot Overview",
        "",
        f"- Benchmark ID: {summary.benchmark_id}",
        f"- Targets completed: {summary.completed_target_count}/{summary.target_count}",
        f"- Failed targets: {summary.failed_target_count}",
        f"- Protein classes: {summary.protein_class_count}",
        f"- Candidates: {summary.candidate_count}",
        "",
        "## Policy Counts",
        "",
        f"- Baseline eligible: {summary.baseline_eligible_count}",
        f"- Recall-driven eligible: {summary.recall_eligible_count}",
        f"- MMEF eligible: {summary.mmef_eligible_count}",
        f"- Baseline strict: {summary.baseline_strict_count}",
        f"- Recall-driven strict: {summary.recall_strict_count}",
        f"- MMEF strict: {summary.mmef_strict_count}",
        f"- Policy agreement rate: {_format_optional(summary.policy_agreement_rate)}",
        f"- Policy disagreement rate: {_format_optional(summary.policy_disagreement_rate)}",
        "",
        "## Target Results",
        "",
    ]
    for result in summary.per_target_results:
        lines.extend(
            [
                f"### {result.target_id}",
                "",
                f"- Class: {result.target_class}",
                f"- Technical success: {'yes' if result.technical_success else 'no'}",
                f"- Stage 8 status: {result.stage8_status}",
                f"- Evidence export: {result.evidence_export_status}",
                f"- Stage 9c status: {result.stage9c_status}",
                f"- Retrospective validation: {result.retrospective_validation_status}",
                f"- Normalized candidates: {result.normalized_candidate_count}",
                f"- Baseline eligible: {result.baseline_eligible_count}",
                f"- Recall eligible: {result.recall_eligible_count}",
                f"- MMEF eligible: {result.mmef_eligible_count}",
                f"- Errors: {', '.join(result.errors) if result.errors else 'none'}",
                f"- Warnings: {', '.join(result.warnings) if result.warnings else 'none'}",
                "",
            ]
        )
    lines.extend(
        [
            "## Per-Class Observations",
            "",
        ]
    )
    for item in summary.per_class_summaries:
        lines.append(
            f"- {item.target_class}: targets={item.target_count}, "
            f"candidates={item.candidate_count}, MMEF eligible={item.mmef_eligible_count}"
        )
    lines.extend(
        [
            "",
            "## Limitations And Scientific Safety",
            "",
            "- This pilot does not calculate statistical significance.",
            "- MMEF has not been promoted.",
            "- No ligand coordinates were used in production ranking.",
            "- No expected residues were used in production matching.",
            "- benchmark_policy_ordering is not production ranking.",
            "- Ranking scores are not probabilities.",
            "- Bound-ligand and known-pocket outcomes are post-hoc validation only.",
        ]
    )
    return "\n".join(lines) + "\n"


def _format_optional(value: float | None) -> str:
    return "missing" if value is None else f"{value:.3f}"
