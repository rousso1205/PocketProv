"""Adjacency calculations for conservative Fpocket fragment merging."""

from __future__ import annotations

import math

from pydantic import BaseModel, Field

from pocket_platform.config import PocketMergingSettings
from pocket_platform.matching.residue_contact import identity_key
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate


class CandidatePairEvaluation(BaseModel):
    """Auditable pairwise decision before connected-component merging."""

    candidate_ids: tuple[str, str]
    minimum_sphere_distance_angstrom: float | None = Field(default=None, ge=0.0)
    alpha_sphere_connectivity: bool
    residue_overlap: float = Field(ge=0.0, le=1.0)
    shared_literature_evidence: list[str] = Field(default_factory=list)
    same_literature_pocket: bool
    expansion_ratio: float | None = Field(default=None, ge=0.0)
    criteria_passed: list[str] = Field(default_factory=list)
    criteria_failed: list[str] = Field(default_factory=list)
    should_merge: bool
    rejection_reason: str | None = None


def evaluate_candidate_pair(
    *,
    candidate_a: FpocketCandidate,
    candidate_b: FpocketCandidate,
    settings: PocketMergingSettings,
    same_literature_pocket: bool,
    shared_literature_evidence: list[str] | None = None,
) -> CandidatePairEvaluation:
    """Evaluate whether two parsed Fpocket candidates are merge-adjacent."""

    if candidate_a.candidate_id == candidate_b.candidate_id:
        msg = "candidate pair must contain two distinct candidate IDs"
        raise ValueError(msg)

    shared_evidence = sorted(set(shared_literature_evidence or []))
    minimum_distance = minimum_alpha_sphere_surface_distance(
        candidate_a.alpha_spheres,
        candidate_b.alpha_spheres,
    )
    overlap = residue_overlap_fraction(candidate_a, candidate_b)
    expansion = alpha_sphere_expansion_ratio(
        [*candidate_a.alpha_spheres, *candidate_b.alpha_spheres]
    )
    criteria_passed: list[str] = []
    criteria_failed: list[str] = []

    if minimum_distance is None:
        criteria_failed.append("usable_alpha_sphere_geometry")
    elif minimum_distance <= settings.maximum_alpha_sphere_separation_angstrom:
        criteria_passed.append("alpha_sphere_adjacency")
    else:
        criteria_failed.append("alpha_sphere_adjacency")

    if overlap >= settings.minimum_residue_overlap:
        criteria_passed.append("residue_overlap")
    else:
        criteria_failed.append("residue_overlap")

    if same_literature_pocket:
        criteria_passed.append("same_literature_pocket")
    else:
        criteria_failed.append("same_literature_pocket")

    if shared_evidence:
        criteria_passed.append("shared_literature_evidence")
    else:
        criteria_failed.append("shared_literature_evidence")

    if expansion is None:
        criteria_failed.append("merged_expansion_ratio")
    elif expansion <= settings.maximum_merged_expansion_ratio:
        criteria_passed.append("merged_expansion_ratio")
    else:
        criteria_failed.append("merged_expansion_ratio")

    has_meaningful_evidence = same_literature_pocket or bool(shared_evidence) or (
        overlap >= settings.minimum_residue_overlap
    )
    should_merge = (
        minimum_distance is not None
        and minimum_distance <= settings.maximum_alpha_sphere_separation_angstrom
        and expansion is not None
        and expansion <= settings.maximum_merged_expansion_ratio
        and has_meaningful_evidence
        and (same_literature_pocket or not settings.require_same_literature_pocket)
    )
    rejection_reason = None
    if not should_merge:
        rejection_reason = _rejection_reason(
            minimum_distance=minimum_distance,
            expansion=expansion,
            same_literature_pocket=same_literature_pocket,
            has_meaningful_evidence=has_meaningful_evidence,
            settings=settings,
        )

    return CandidatePairEvaluation(
        candidate_ids=_ordered_pair(candidate_a.candidate_id, candidate_b.candidate_id),
        minimum_sphere_distance_angstrom=minimum_distance,
        alpha_sphere_connectivity=(
            minimum_distance is not None
            and minimum_distance <= settings.maximum_alpha_sphere_separation_angstrom
        ),
        residue_overlap=overlap,
        shared_literature_evidence=shared_evidence,
        same_literature_pocket=same_literature_pocket,
        expansion_ratio=expansion,
        criteria_passed=criteria_passed,
        criteria_failed=criteria_failed,
        should_merge=should_merge,
        rejection_reason=rejection_reason,
    )


def minimum_alpha_sphere_surface_distance(
    alpha_spheres_a: list[AlphaSphere],
    alpha_spheres_b: list[AlphaSphere],
) -> float | None:
    """Return the minimum sphere surface separation between two candidates."""

    if not alpha_spheres_a or not alpha_spheres_b:
        return None
    return min(
        _sphere_surface_distance(sphere_a, sphere_b)
        for sphere_a in alpha_spheres_a
        for sphere_b in alpha_spheres_b
    )


def residue_overlap_fraction(candidate_a: FpocketCandidate, candidate_b: FpocketCandidate) -> float:
    """Return an overlap coefficient over full candidate residue identities."""

    residues_a = {identity_key(residue) for residue in candidate_a.residues}
    residues_b = {identity_key(residue) for residue in candidate_b.residues}
    smaller_size = min(len(residues_a), len(residues_b))
    if smaller_size == 0:
        return 0.0
    return len(residues_a & residues_b) / smaller_size


def alpha_sphere_expansion_ratio(alpha_spheres: list[AlphaSphere]) -> float | None:
    """Estimate merged diffuseness from the union alpha-sphere bounding diagonal."""

    if not alpha_spheres:
        return None
    diagonal = _bounding_diagonal(alpha_spheres)
    largest_radius = max(sphere.radius_angstrom for sphere in alpha_spheres)
    if diagonal == 0.0:
        return 1.0
    return diagonal / max(largest_radius * 2.0, 1e-9)


def _sphere_surface_distance(sphere_a: AlphaSphere, sphere_b: AlphaSphere) -> float:
    center_distance = math.sqrt(
        ((sphere_a.center.x - sphere_b.center.x) ** 2)
        + ((sphere_a.center.y - sphere_b.center.y) ** 2)
        + ((sphere_a.center.z - sphere_b.center.z) ** 2)
    )
    return max(0.0, center_distance - sphere_a.radius_angstrom - sphere_b.radius_angstrom)


def _bounding_diagonal(alpha_spheres: list[AlphaSphere]) -> float:
    xs = [sphere.center.x for sphere in alpha_spheres]
    ys = [sphere.center.y for sphere in alpha_spheres]
    zs = [sphere.center.z for sphere in alpha_spheres]
    return math.sqrt(
        ((max(xs) - min(xs)) ** 2)
        + ((max(ys) - min(ys)) ** 2)
        + ((max(zs) - min(zs)) ** 2)
    )


def _ordered_pair(candidate_id_a: str, candidate_id_b: str) -> tuple[str, str]:
    return tuple(sorted((candidate_id_a, candidate_id_b)))  # type: ignore[return-value]


def _rejection_reason(
    *,
    minimum_distance: float | None,
    expansion: float | None,
    same_literature_pocket: bool,
    has_meaningful_evidence: bool,
    settings: PocketMergingSettings,
) -> str:
    if minimum_distance is None:
        return "candidate_lacks_usable_alpha_sphere_geometry"
    if minimum_distance > settings.maximum_alpha_sphere_separation_angstrom:
        return "alpha_sphere_separation_above_threshold"
    if settings.require_same_literature_pocket and not same_literature_pocket:
        return "different_literature_pockets"
    if not has_meaningful_evidence:
        return "no_meaningful_shared_evidence"
    if expansion is None:
        return "missing_merged_expansion_ratio"
    if expansion > settings.maximum_merged_expansion_ratio:
        return "merged_expansion_ratio_above_threshold"
    return "merge_criteria_not_satisfied"
