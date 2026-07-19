"""Merge fragmented Fpocket candidates without ranking or ligand validation."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from statistics import mean

from pydantic import BaseModel, Field

from pocket_platform.config import PocketMergingSettings
from pocket_platform.matching.pocket_matcher import CandidatePocketMatchAudit
from pocket_platform.matching.residue_contact import identity_key
from pocket_platform.merging.adjacency import (
    CandidatePairEvaluation,
    alpha_sphere_expansion_ratio,
    evaluate_candidate_pair,
)
from pocket_platform.schemas.common import FileArtifact, ResidueIdentity, WarningRecord
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate
from pocket_platform.schemas.matching import (
    MergeDecision,
    MergedPocket,
    PocketMatchMetrics,
    PocketMatchResult,
)


class MergedPocketAudit(BaseModel):
    """Auditable merged pocket with union geometry and recalculated metrics."""

    merged_pocket: MergedPocket
    component_match_results: list[PocketMatchResult]
    union_alpha_spheres: list[AlphaSphere] = Field(default_factory=list)
    union_residues: list[ResidueIdentity] = Field(default_factory=list)
    union_source_artifacts: list[FileArtifact] = Field(default_factory=list)
    merged_literature_recall: float = Field(ge=0.0, le=1.0)
    merged_candidate_precision: float = Field(ge=0.0, le=1.0)
    merged_jaccard_similarity: float = Field(ge=0.0, le=1.0)
    spatial_compactness: float | None = Field(default=None, ge=0.0)
    warnings: list[WarningRecord] = Field(default_factory=list)


class PocketMergingResult(BaseModel):
    """Complete audit output for fragmented pocket merging."""

    merged_pockets: list[MergedPocketAudit] = Field(default_factory=list)
    rejected_proposals: list[CandidatePairEvaluation] = Field(default_factory=list)
    pair_evaluations: list[CandidatePairEvaluation] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)


class MergeEngine:
    """Evaluate and merge adjacent Fpocket fragments for one analysis stage."""

    def __init__(self, settings: PocketMergingSettings) -> None:
        self.settings = settings

    def merge(
        self,
        *,
        candidates: list[FpocketCandidate],
        match_audits: list[CandidatePocketMatchAudit],
    ) -> PocketMergingResult:
        """Build an adjacency graph and merge eligible connected components."""

        _validate_unique_candidate_ids(candidates)
        candidates_by_id = {candidate.candidate_id: candidate for candidate in candidates}
        audits_by_candidate = _audits_by_candidate(match_audits)
        pair_evaluations: list[CandidatePairEvaluation] = []
        rejected_proposals: list[CandidatePairEvaluation] = []
        adjacency: dict[str, set[str]] = defaultdict(set)

        sorted_candidates = sorted(candidates, key=lambda item: item.candidate_id)
        for index, candidate_a in enumerate(sorted_candidates):
            for candidate_b in sorted_candidates[index + 1 :]:
                evaluation = evaluate_candidate_pair(
                    candidate_a=candidate_a,
                    candidate_b=candidate_b,
                    settings=self.settings,
                    same_literature_pocket=_same_literature_pocket(
                        candidate_a.candidate_id,
                        candidate_b.candidate_id,
                        audits_by_candidate,
                    ),
                    shared_literature_evidence=_shared_literature_evidence(
                        candidate_a.candidate_id,
                        candidate_b.candidate_id,
                        audits_by_candidate,
                    ),
                )
                pair_evaluations.append(evaluation)
                if evaluation.should_merge:
                    left, right = evaluation.candidate_ids
                    adjacency[left].add(right)
                    adjacency[right].add(left)
                else:
                    rejected_proposals.append(evaluation)

        merged_pockets = [
            self._build_merged_pocket(
                component_ids=component_ids,
                candidates_by_id=candidates_by_id,
                audits_by_candidate=audits_by_candidate,
            )
            for component_ids in _connected_components(adjacency)
            if len(component_ids) > 1
        ]
        return PocketMergingResult(
            merged_pockets=merged_pockets,
            rejected_proposals=rejected_proposals,
            pair_evaluations=pair_evaluations,
        )

    def _build_merged_pocket(
        self,
        *,
        component_ids: list[str],
        candidates_by_id: dict[str, FpocketCandidate],
        audits_by_candidate: dict[str, list[CandidatePocketMatchAudit]],
    ) -> MergedPocketAudit:
        ordered_ids = sorted(component_ids)
        components = [candidates_by_id[candidate_id] for candidate_id in ordered_ids]
        component_audits = [
            audit
            for candidate_id in ordered_ids
            for audit in audits_by_candidate.get(candidate_id, [])
        ]
        component_match_results = [audit.match_result for audit in component_audits]
        union_alpha_spheres = _union_alpha_spheres(components)
        union_residues = _union_residues(components)
        metrics = _recalculate_merged_metrics(component_audits, union_residues)
        merged_id = "merged_" + "_".join(ordered_ids)
        merge_decision = MergeDecision(
            decision_id=f"{merged_id}:decision",
            candidate_ids=ordered_ids,
            should_merge=True,
            reason="connected fragmented candidates satisfy geometry and literature criteria",
            spatially_adjacent=True,
            same_literature_pocket=_component_same_literature_pocket(component_audits),
            ligand_validation_only=False,
        )
        merged_pocket = MergedPocket(
            merged_id=merged_id,
            component_candidates=components,
            merge_decision=merge_decision,
            metrics=metrics,
        )
        compactness = alpha_sphere_expansion_ratio(union_alpha_spheres)
        return MergedPocketAudit(
            merged_pocket=merged_pocket,
            component_match_results=component_match_results,
            union_alpha_spheres=union_alpha_spheres,
            union_residues=union_residues,
            union_source_artifacts=_union_source_artifacts(components),
            merged_literature_recall=metrics.literature_recall or 0.0,
            merged_candidate_precision=metrics.candidate_precision or 0.0,
            merged_jaccard_similarity=metrics.jaccard_similarity or 0.0,
            spatial_compactness=compactness,
        )


def _validate_unique_candidate_ids(candidates: list[FpocketCandidate]) -> None:
    candidate_ids = [candidate.candidate_id for candidate in candidates]
    if len(candidate_ids) != len(set(candidate_ids)):
        msg = "Fpocket candidate IDs must be unique before merging"
        raise ValueError(msg)


def _audits_by_candidate(
    match_audits: list[CandidatePocketMatchAudit],
) -> dict[str, list[CandidatePocketMatchAudit]]:
    audits: dict[str, list[CandidatePocketMatchAudit]] = defaultdict(list)
    for audit in match_audits:
        candidate_id = audit.match_result.fpocket_candidate.candidate_id
        audits[candidate_id].append(audit)
    return audits


def _same_literature_pocket(
    candidate_id_a: str,
    candidate_id_b: str,
    audits_by_candidate: dict[str, list[CandidatePocketMatchAudit]],
) -> bool:
    return bool(
        _matched_literature_pocket_ids(audits_by_candidate.get(candidate_id_a, []))
        & _matched_literature_pocket_ids(audits_by_candidate.get(candidate_id_b, []))
    )


def _matched_literature_pocket_ids(audits: list[CandidatePocketMatchAudit]) -> set[str]:
    return {
        audit.match_result.interface_mapping.literature_pocket.pocket_id
        for audit in audits
        if audit.accepted and audit.match_result.metrics.matched_literature_residue_count > 0
    }


def _shared_literature_evidence(
    candidate_id_a: str,
    candidate_id_b: str,
    audits_by_candidate: dict[str, list[CandidatePocketMatchAudit]],
) -> list[str]:
    evidence_a = _matched_source_mention_ids(audits_by_candidate.get(candidate_id_a, []))
    evidence_b = _matched_source_mention_ids(audits_by_candidate.get(candidate_id_b, []))
    return sorted(evidence_a & evidence_b)


def _matched_source_mention_ids(audits: list[CandidatePocketMatchAudit]) -> set[str]:
    return {
        residue_audit.source_mention_id
        for audit in audits
        for residue_audit in audit.residue_audits
        if residue_audit.is_match
    }


def _connected_components(adjacency: dict[str, set[str]]) -> list[list[str]]:
    seen: set[str] = set()
    components: list[list[str]] = []
    for start in sorted(adjacency):
        if start in seen:
            continue
        stack = [start]
        component: set[str] = set()
        while stack:
            current = stack.pop()
            if current in component:
                continue
            component.add(current)
            stack.extend(sorted(adjacency[current] - component, reverse=True))
        seen.update(component)
        components.append(sorted(component))
    return components


def _union_alpha_spheres(candidates: list[FpocketCandidate]) -> list[AlphaSphere]:
    spheres: list[AlphaSphere] = []
    seen: set[tuple[str, str]] = set()
    for candidate in sorted(candidates, key=lambda item: item.candidate_id):
        for sphere in candidate.alpha_spheres:
            key = (candidate.candidate_id, sphere.sphere_id)
            if key not in seen:
                seen.add(key)
                spheres.append(sphere)
    return spheres


def _union_residues(candidates: list[FpocketCandidate]) -> list[ResidueIdentity]:
    residues: dict[tuple[str | None, str, int, str | None], ResidueIdentity] = {}
    for candidate in candidates:
        for residue in candidate.residues:
            residues.setdefault(identity_key(residue), residue)
    return [residues[key] for key in sorted(residues, key=_residue_sort_key)]


def _residue_sort_key(key: tuple[str | None, str, int, str | None]) -> tuple[str, str, int, str]:
    chain_id, residue_name, residue_number, insertion_code = key
    return (chain_id or "", residue_name, residue_number, insertion_code or "")


def _union_source_artifacts(candidates: list[FpocketCandidate]) -> list[FileArtifact]:
    artifacts: dict[tuple[str | None, Path], FileArtifact] = {}
    for candidate in candidates:
        for artifact in [candidate.pocket_atom_file, *candidate.source_files]:
            artifacts.setdefault((artifact.artifact_id, artifact.path), artifact)
    return [
        artifacts[key]
        for key in sorted(artifacts, key=lambda item: (item[0] or "", item[1].as_posix()))
    ]


def _recalculate_merged_metrics(
    component_audits: list[CandidatePocketMatchAudit],
    union_residues: list[ResidueIdentity],
) -> PocketMatchMetrics:
    denominator_source_ids = sorted(
        {
            source_id
            for audit in component_audits
            for source_id in audit.match_result.metrics.denominator_source_ids
        }
    )
    matched_source_ids = sorted(
        {
            residue_audit.source_mention_id
            for audit in component_audits
            for residue_audit in audit.residue_audits
            if residue_audit.is_match
        }
    )
    denominator = len(denominator_source_ids)
    matched_count = len(set(matched_source_ids) & set(denominator_source_ids))
    recall = 0.0 if denominator == 0 else matched_count / denominator
    candidate_residue_keys = {identity_key(residue) for residue in union_residues}
    literature_residue_keys = {
        identity_key(residue_audit.contact.residue)
        for audit in component_audits
        for residue_audit in audit.residue_audits
    }
    matched_residue_keys = {
        identity_key(residue_audit.contact.residue)
        for audit in component_audits
        for residue_audit in audit.residue_audits
        if residue_audit.is_match
    }
    candidate_precision = (
        0.0
        if not candidate_residue_keys
        else len(candidate_residue_keys & matched_residue_keys) / len(candidate_residue_keys)
    )
    union_keys = literature_residue_keys | candidate_residue_keys
    jaccard = (
        0.0
        if not union_keys
        else len(literature_residue_keys & candidate_residue_keys) / len(union_keys)
    )
    minimum_distances = _minimum_distances_by_literature_residue(component_audits)
    mean_distance = mean(minimum_distances.values()) if minimum_distances else None
    return PocketMatchMetrics(
        literature_recall=recall,
        candidate_precision=candidate_precision,
        jaccard_similarity=jaccard,
        mean_residue_to_pocket_distance_angstrom=mean_distance,
        ranking_score=None,
        literature_residue_denominator=denominator,
        matched_literature_residue_count=matched_count,
        denominator_basis="successfully_mapped_residues",
        denominator_source_ids=denominator_source_ids,
    )


def _minimum_distances_by_literature_residue(
    component_audits: list[CandidatePocketMatchAudit],
) -> dict[tuple[str, tuple[str | None, str, int, str | None]], float]:
    distances: dict[tuple[str, tuple[str | None, str, int, str | None]], float] = {}
    for audit in component_audits:
        for residue_audit in audit.residue_audits:
            distance = residue_audit.contact.minimum_distance_angstrom
            if distance is None:
                continue
            key = (
                residue_audit.source_mention_id,
                identity_key(residue_audit.contact.residue),
            )
            if key not in distances or distance < distances[key]:
                distances[key] = distance
    return distances


def _component_same_literature_pocket(component_audits: list[CandidatePocketMatchAudit]) -> bool:
    pocket_ids = {
        audit.match_result.interface_mapping.literature_pocket.pocket_id
        for audit in component_audits
        if audit.accepted
    }
    return len(pocket_ids) == 1
