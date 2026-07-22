"""Deterministic reporting helpers for Stage 9c benchmark outputs."""

from __future__ import annotations

from pocket_platform.evaluation.benchmark_models import (
    AdapterFailureRecord,
    BenchmarkPolicySummary,
)


def benchmark_summary_markdown(
    summary: BenchmarkPolicySummary,
    failures: list[AdapterFailureRecord],
) -> str:
    """Render a deterministic Markdown benchmark summary."""

    lines = [
        "# Stage 9c Policy Comparison Benchmark",
        "",
        f"- Benchmark ID: {summary.benchmark_id}",
        f"- Benchmark status: {summary.benchmark_status.value}",
        f"- Technical success: {'yes' if summary.technical_success else 'no'}",
        (
            "- Scientific interpretation ready: "
            f"{'yes' if summary.scientific_interpretation_ready else 'no'}"
        ),
        f"- Targets: {summary.target_count}",
        f"- Candidates: {summary.candidate_count}",
        f"- Ordering label: {summary.ordering_label}",
        "",
        "## Policy Eligibility Counts",
        "",
        f"- Baseline eligible: {summary.baseline_eligible_count}",
        f"- Recall-driven eligible: {summary.recall_eligible_count}",
        f"- MMEF eligible: {summary.mmef_eligible_count}",
        "",
        "## Strict Acceptance Counts",
        "",
        f"- Baseline strict: {summary.baseline_strict_count}",
        f"- Recall-driven strict: {summary.recall_strict_count}",
        f"- MMEF strict: {summary.mmef_strict_count}",
        "",
        "## Agreement",
        "",
        f"- Agreement rate: {summary.policy_agreement_rate:.3f}",
        f"- Disagreement rate: {summary.policy_disagreement_rate:.3f}",
        f"- Indeterminate rate: {summary.indeterminate_rate:.3f}",
        "",
        "## Per-Target Summary",
        "",
        "| Target | Class | Candidates | Baseline Eligible | Recall Eligible | MMEF Eligible |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    lines.extend(
        (
            f"| {target.target_id} | {target.target_class} | {target.total_candidates} | "
            f"{target.baseline_eligible_count} | {target.recall_eligible_count} | "
            f"{target.mmef_eligible_count} |"
        )
        for target in summary.per_target_summaries
    )
    lines.extend(
        [
            "",
            "## Per-Class Summary",
            "",
            (
                "| Class | Targets | Candidates | Baseline Eligible | "
                "Recall Eligible | MMEF Eligible |"
            ),
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    lines.extend(
        (
            f"| {item.target_class} | {item.target_count} | {item.candidate_count} | "
            f"{item.baseline_eligible_count} | {item.recall_eligible_count} | "
            f"{item.mmef_eligible_count} |"
        )
        for item in summary.per_class_summaries
    )
    lines.extend(
        [
            "",
            "## Adapter Failures",
            "",
        ]
    )
    lines.extend(
        [f"- {failure.target_id}: {failure.reason}" for failure in failures] or ["- None"]
    )
    lines.extend(
        [
            "",
            "## Scientific Caveats",
            "",
            "- Stage 9c compares policies only; it does not claim MMEF is better.",
            "- Ranking scores are not probabilities.",
            "- No ligand coordinates were used.",
            "- No production Stage 1-8 behavior was modified.",
            "- `benchmark_policy_ordering` is not production ranking.",
        ]
    )
    return "\n".join(lines) + "\n"
