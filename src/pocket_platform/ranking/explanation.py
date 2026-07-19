"""Deterministic explanations for baseline pocket ranking scores."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from pocket_platform.ranking.scorer import RankingComponent

PocketKind = Literal["unmerged", "merged"]


def build_ranking_explanation(
    *,
    pocket_id: str,
    pocket_kind: PocketKind,
    ranking_score: float,
    components: list[RankingComponent],
    mapping_ambiguity_remains: bool,
    fpocket_descriptors_incomplete: bool,
) -> str:
    """Create a deterministic human-readable ranking explanation."""

    available = [component for component in components if component.is_available]
    unavailable = [component.name for component in components if not component.is_available]
    strongest = sorted(
        available,
        key=lambda item: (-item.normalized_contribution, item.name),
    )
    strongest_text = (
        f"strongest evidence is {strongest[0].name}"
        if strongest and strongest[0].normalized_contribution > 0.0
        else "no positive evidence component dominates"
    )
    weak_components = [
        component.name
        for component in available
        if component.raw_value is not None and component.raw_value < 0.5
    ]
    weak_text = (
        "weak evidence: " + ", ".join(sorted(weak_components))
        if weak_components
        else "no weak available component below 0.5"
    )
    missing_text = (
        "missing evidence: " + ", ".join(sorted(unavailable))
        if unavailable
        else "no evidence components are missing"
    )
    ambiguity_text = (
        "mapping ambiguity remains"
        if mapping_ambiguity_remains
        else "mapping ambiguity is not indicated"
    )
    descriptor_text = (
        "Fpocket descriptors are incomplete"
        if fpocket_descriptors_incomplete
        else "Fpocket descriptor incompleteness is not indicated"
    )
    comparison_text = (
        "higher score outranks lower-scoring candidates through larger normalized contributions"
    )
    return (
        f"{pocket_id} is a {pocket_kind} pocket with ranking score "
        f"{ranking_score:.6f} labelled score_not_probability; {strongest_text}; "
        f"{weak_text}; {missing_text}; {ambiguity_text}; {descriptor_text}; "
        f"{comparison_text}."
    )
