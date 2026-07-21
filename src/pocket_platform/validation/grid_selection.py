"""Validation adapters for selected ranked pockets and grid geometry."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field

from pocket_platform.schemas.common import AtomCoordinate, ResidueIdentity
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate
from pocket_platform.schemas.grid import SelectedPocketReference
from pocket_platform.structure.parser import StructureParseResult


class RankedPocketSelection(BaseModel):
    """Frozen ranked result consumed by validation without reranking."""

    result_id: str = Field(min_length=1)
    pocket_kind: Literal["unmerged", "merged"]
    source_component_ids: list[str] = Field(min_length=1)
    chains_represented: list[str] = Field(default_factory=list)
    ranking_score: float = Field(ge=0.0, le=1.0)
    score_label: Literal["score_not_probability"] = "score_not_probability"


class ResolvedSelectedPocketGeometry(BaseModel):
    """Selected pocket geometry resolved from ranked IDs and parsed structure atoms."""

    selected: RankedPocketSelection
    source_reference: SelectedPocketReference
    candidates: list[FpocketCandidate]
    alpha_spheres: list[AlphaSphere]
    pocket_heavy_atoms: list[AtomCoordinate]
    protein_heavy_atoms: list[AtomCoordinate]


class DockingBox(BaseModel):
    """Docking-box metadata derived from retained grid points only."""

    center_x: float
    center_y: float
    center_z: float
    size_x: float
    size_y: float
    size_z: float
    min_x: float
    min_y: float
    min_z: float
    max_x: float
    max_y: float
    max_z: float
    grid_spacing_angstrom: float
    final_grid_point_count: int = Field(ge=0)


def selected_pocket_reference(
    selection: RankedPocketSelection,
    candidates: list[FpocketCandidate],
    *,
    provenance: str = "validation_selected_ranked_pocket",
) -> SelectedPocketReference:
    """Create a selected-pocket reference without fabricating merge objects."""

    return SelectedPocketReference(
        kind=selection.pocket_kind,
        selected_result_id=selection.result_id,
        source_component_ids=selection.source_component_ids,
        chain_ids=selection.chains_represented,
        source_files=[
            artifact
            for candidate in candidates
            for artifact in [candidate.pocket_atom_file, *candidate.source_files]
        ],
        provenance=provenance,
    )


def resolve_selected_pocket_geometry(
    *,
    selection: RankedPocketSelection,
    fpocket_candidates: list[FpocketCandidate],
    structure: StructureParseResult,
) -> ResolvedSelectedPocketGeometry:
    """Resolve selected Fpocket candidate IDs to alpha spheres and atoms."""

    by_id = {candidate.candidate_id: candidate for candidate in fpocket_candidates}
    selected_candidates = []
    for candidate_id in selection.source_component_ids:
        try:
            selected_candidates.append(by_id[candidate_id])
        except KeyError as error:
            msg = f"selected component not found in Fpocket candidates: {candidate_id}"
            raise ValueError(msg) from error
    selected_candidates = sorted(
        selected_candidates,
        key=lambda candidate: candidate.candidate_id,
    )
    alpha_spheres = [
        sphere for candidate in selected_candidates for sphere in candidate.alpha_spheres
    ]
    if not alpha_spheres:
        msg = "selected result has no alpha spheres"
        raise ValueError(msg)
    selected_residue_keys = {
        _identity_key(residue)
        for candidate in selected_candidates
        for residue in candidate.residues
    }
    pocket_atoms = [
        atom
        for record in structure.residue_records
        if _identity_key(record.identity) in selected_residue_keys
        for atom in record.heavy_atom_coordinates
    ]
    if not pocket_atoms:
        msg = "selected pocket residues could not be resolved to structure atoms"
        raise ValueError(msg)
    protein_atoms = [
        atom for record in structure.residue_records for atom in record.heavy_atom_coordinates
    ]
    return ResolvedSelectedPocketGeometry(
        selected=selection,
        source_reference=selected_pocket_reference(selection, selected_candidates),
        candidates=selected_candidates,
        alpha_spheres=alpha_spheres,
        pocket_heavy_atoms=pocket_atoms,
        protein_heavy_atoms=protein_atoms,
    )


def docking_box_from_grid_points(
    points: list[AtomCoordinate],
    *,
    grid_spacing_angstrom: float,
) -> DockingBox:
    """Build docking-box metadata from final grid coordinates."""

    if not points:
        msg = "cannot build docking box from an empty final grid"
        raise ValueError(msg)
    xs = [point.x for point in points]
    ys = [point.y for point in points]
    zs = [point.z for point in points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    size_x = max_x - min_x
    size_y = max_y - min_y
    size_z = max_z - min_z
    if size_x <= 0.0 or size_y <= 0.0 or size_z <= 0.0:
        msg = "docking box has non-positive dimension"
        raise ValueError(msg)
    return DockingBox(
        center_x=(min_x + max_x) / 2.0,
        center_y=(min_y + max_y) / 2.0,
        center_z=(min_z + max_z) / 2.0,
        size_x=size_x,
        size_y=size_y,
        size_z=size_z,
        min_x=min_x,
        min_y=min_y,
        min_z=min_z,
        max_x=max_x,
        max_y=max_y,
        max_z=max_z,
        grid_spacing_angstrom=grid_spacing_angstrom,
        final_grid_point_count=len(points),
    )


def nearest_protein_atom_distances(
    points: list[AtomCoordinate],
    atoms: list[AtomCoordinate],
) -> tuple[float | None, float | None]:
    """Return min/max nearest protein atom distances for grid audit."""

    if not points or not atoms:
        return None, None
    distances = [min(_distance(point, atom) for atom in atoms) for point in points]
    return min(distances), max(distances)


def _identity_key(identity: ResidueIdentity) -> tuple[str | None, str, int, str | None]:
    return (
        identity.chain_id,
        identity.residue_name,
        identity.residue_number,
        identity.insertion_code,
    )


def _distance(first: AtomCoordinate, second: AtomCoordinate) -> float:
    return math.sqrt(
        ((first.x - second.x) ** 2)
        + ((first.y - second.y) ** 2)
        + ((first.z - second.z) ** 2)
    )
