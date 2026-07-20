from __future__ import annotations

import itertools

import numpy as np

from binding_pocket.models import CandidatePocket


def consider_fragment_merges(
    pockets: list[CandidatePocket],
    literature_keys: set[tuple[str, int]],
    ligand_residue_numbers: set[int] | None = None,
    max_center_distance: float = 16.0,
) -> tuple[list[CandidatePocket], list[dict[str, object]]]:
    ligand_residue_numbers = ligand_residue_numbers or set()
    candidates = list(pockets)
    considered: list[dict[str, object]] = []

    for first, second in itertools.combinations(pockets, 2):
        adjacent = _center_distance(first, second) <= max_center_distance
        same_literature_pocket = _has_literature_bridge(first, second, literature_keys)
        ligand_bridged = _is_ligand_bridged(first, second, ligand_residue_numbers)
        should_merge = adjacent and (same_literature_pocket or ligand_bridged)

        considered.append(
            {
                "components": [first.pocket_id, second.pocket_id],
                "spatially_adjacent": adjacent,
                "same_literature_defined_pocket": same_literature_pocket,
                "ligand_bridged": ligand_bridged,
                "merged": should_merge,
            }
        )

        if should_merge:
            candidates.append(_merge_pair(first, second))

    return candidates, considered


def _merge_pair(first: CandidatePocket, second: CandidatePocket) -> CandidatePocket:
    residues_by_label = {residue.label: residue for residue in [*first.residues, *second.residues]}
    residues = list(residues_by_label.values())
    center = np.mean([residue.center for residue in residues], axis=0)
    radius = max(float(np.linalg.norm(residue.center - center)) for residue in residues)
    component_ids = sorted(
        set(first.component_ids or [first.pocket_id]) | set(second.component_ids or [second.pocket_id])
    )
    return CandidatePocket(
        pocket_id=int("".join(str(item) for item in component_ids)),
        residues=residues,
        center=center,
        radius_angstrom=radius,
        fpocket_score=_mean_optional(first.fpocket_score, second.fpocket_score),
        druggability_score=_mean_optional(first.druggability_score, second.druggability_score),
        volume=sum(value for value in [first.volume, second.volume] if value is not None) or None,
        alpha_sphere_count=sum(
            value for value in [first.alpha_sphere_count, second.alpha_sphere_count] if value is not None
        )
        or None,
        pocket_atom_file=None,
        component_ids=component_ids,
    )


def _center_distance(first: CandidatePocket, second: CandidatePocket) -> float:
    return float(np.linalg.norm(first.center - second.center))


def _has_literature_bridge(
    first: CandidatePocket,
    second: CandidatePocket,
    literature_keys: set[tuple[str, int]],
) -> bool:
    first_keys = {(residue.residue_name, residue.residue_number) for residue in first.residues}
    second_keys = {(residue.residue_name, residue.residue_number) for residue in second.residues}
    return bool(first_keys & literature_keys) and bool(second_keys & literature_keys)


def _is_ligand_bridged(
    first: CandidatePocket,
    second: CandidatePocket,
    ligand_residue_numbers: set[int],
) -> bool:
    if not ligand_residue_numbers:
        return False
    first_numbers = {residue.residue_number for residue in first.residues}
    second_numbers = {residue.residue_number for residue in second.residues}
    return bool(first_numbers & ligand_residue_numbers) and bool(second_numbers & ligand_residue_numbers)


def _mean_optional(first: float | None, second: float | None) -> float | None:
    values = [value for value in [first, second] if value is not None]
    return sum(values) / len(values) if values else None
