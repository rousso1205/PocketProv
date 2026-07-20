from __future__ import annotations

import numpy as np

from binding_pocket.models import CandidatePocket, ResidueMappingRecord, ResidueMention


def rank_pockets(
    pockets: list[CandidatePocket],
    mentions: list[ResidueMention],
) -> list[CandidatePocket]:
    mention_keys = {mention.key_without_chain for mention in mentions}
    mentions_by_key = {}
    for mention in mentions:
        mentions_by_key.setdefault(mention.key_without_chain, []).append(mention)

    for pocket in pockets:
        matched_residues = [
            residue
            for residue in pocket.residues
            if (residue.residue_name, residue.residue_number) in mention_keys
        ]
        matched_mentions = [
            mention
            for residue in matched_residues
            for mention in mentions_by_key.get((residue.residue_name, residue.residue_number), [])
        ]

        total_literature = max(len(mention_keys), 1)
        pocket.literature_overlap = len(matched_residues) / total_literature
        confidence = (
            sum(mention.confidence for mention in matched_mentions) / len(matched_mentions)
            if matched_mentions
            else 0.0
        )
        density_bonus = min(len(pocket.residues) / 20, 1.0)
        pocket.final_score = (
            0.65 * pocket.literature_overlap
            + 0.25 * confidence
            + 0.10 * density_bonus
        )
        pocket.matched_mentions = matched_mentions
        pocket.matched_residues = matched_residues

    return sorted(pockets, key=lambda pocket: pocket.final_score, reverse=True)


def rank_pockets_from_mapping(
    pockets: list[CandidatePocket],
    mapping_records: list[ResidueMappingRecord],
) -> list[CandidatePocket]:
    literature_keys = {
        (record.mapped_residue_name, record.mapped_residue_number)
        for record in mapping_records
        if record.mapped_residue_name is not None and record.mapped_residue_number is not None
    }
    denominator = len(literature_keys)

    for pocket in pockets:
        pocket_keys = {(residue.residue_name, residue.residue_number) for residue in pocket.residues}
        matched_keys = pocket_keys & literature_keys
        pocket.matched_residues = [
            residue
            for residue in pocket.residues
            if (residue.residue_name, residue.residue_number) in matched_keys
        ]
        pocket.literature_recall = len(matched_keys) / denominator if denominator else 0.0
        pocket.candidate_precision = len(matched_keys) / len(pocket_keys) if pocket_keys else 0.0
        union_size = len(pocket_keys | literature_keys)
        pocket.jaccard_similarity = len(matched_keys) / union_size if union_size else 0.0
        pocket.literature_overlap = pocket.literature_recall
        pocket.mean_residue_to_pocket_distance = _mean_distance_to_center(pocket)

        fpocket_component = _normalize_optional(pocket.fpocket_score, default=0.5)
        druggability_component = _normalize_optional(pocket.druggability_score, default=0.5)
        distance_component = _distance_component(pocket.mean_residue_to_pocket_distance)
        pocket.final_score = (
            0.40 * pocket.literature_recall
            + 0.25 * pocket.candidate_precision
            + 0.20 * pocket.jaccard_similarity
            + 0.10 * fpocket_component
            + 0.05 * druggability_component
            + 0.00 * distance_component
        )

    return sorted(pockets, key=lambda pocket: pocket.final_score, reverse=True)


def _mean_distance_to_center(pocket: CandidatePocket) -> float | None:
    if not pocket.matched_residues:
        return None
    return float(np.mean([np.linalg.norm(residue.center - pocket.center) for residue in pocket.matched_residues]))


def _normalize_optional(value: float | None, default: float) -> float:
    if value is None:
        return default
    return max(0.0, min(float(value), 1.0))


def _distance_component(value: float | None) -> float:
    if value is None:
        return 0.0
    return max(0.0, min(1.0, 1.0 - value / 20.0))
