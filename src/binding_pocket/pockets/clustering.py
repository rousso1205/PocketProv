from __future__ import annotations

import numpy as np

from binding_pocket.models import CandidatePocket, StructureResidue


def cluster_candidate_pockets(
    residues: list[StructureResidue],
    radius_angstrom: float = 8.0,
    max_pockets: int = 12,
) -> list[CandidatePocket]:
    """Create rough candidate pockets by grouping nearby residue centers.

    This is a local fallback, not a replacement for Fpocket. It lets the MVP
    demonstrate residue matching and visualization before native tools are wired.
    """

    remaining = list(residues)
    pockets: list[CandidatePocket] = []
    pocket_id = 1

    while remaining and len(pockets) < max_pockets:
        seed = remaining[0]
        cluster = [
            residue
            for residue in remaining
            if float(np.linalg.norm(residue.center - seed.center)) <= radius_angstrom
        ]
        center = np.mean([residue.center for residue in cluster], axis=0)
        radius = max(float(np.linalg.norm(residue.center - center)) for residue in cluster)
        pockets.append(
            CandidatePocket(
                pocket_id=pocket_id,
                residues=cluster,
                center=center,
                radius_angstrom=max(radius, radius_angstrom),
                component_ids=[pocket_id],
            )
        )
        cluster_ids = {id(residue) for residue in cluster}
        remaining = [residue for residue in remaining if id(residue) not in cluster_ids]
        pocket_id += 1

    return pockets
