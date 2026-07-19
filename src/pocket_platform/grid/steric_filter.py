"""Protein van der Waals clash filtering for pocket grid points."""

from __future__ import annotations

import importlib
from typing import Any

from pydantic import BaseModel, Field

from pocket_platform.schemas.common import AtomCoordinate, WarningRecord
from pocket_platform.schemas.grid import GridPoint

DEFAULT_VDW_RADIUS = 1.70
VDW_RADII: dict[str, float] = {
    "H": 1.20,
    "C": 1.70,
    "N": 1.55,
    "O": 1.52,
    "F": 1.47,
    "P": 1.80,
    "S": 1.80,
    "CL": 1.75,
    "BR": 1.85,
    "I": 1.98,
}


class StericFilterResult(BaseModel):
    """Auditable van der Waals clash filtering result."""

    retained_points: list[GridPoint]
    removed_count: int = Field(ge=0)
    warnings: list[WarningRecord] = Field(default_factory=list)


def filter_steric_clashes(
    *,
    points: list[GridPoint],
    protein_atoms: list[AtomCoordinate],
    clash_tolerance_angstrom: float,
) -> StericFilterResult:
    """Remove grid points inside protein atom van der Waals volumes."""

    if clash_tolerance_angstrom < 0.0:
        msg = "clash_tolerance_angstrom must be non-negative"
        raise ValueError(msg)
    if not points or not protein_atoms:
        return StericFilterResult(
            retained_points=points,
            removed_count=0,
            warnings=[] if protein_atoms else [_no_protein_atom_warning()],
        )

    atom_coordinates = [(atom.x, atom.y, atom.z) for atom in protein_atoms]
    spatial: Any = importlib.import_module("scipy.spatial")
    tree = spatial.cKDTree(atom_coordinates)
    max_radius = max(_vdw_radius(atom) for atom in protein_atoms)
    retained: list[GridPoint] = []
    for point in points:
        coordinate = (point.coordinate.x, point.coordinate.y, point.coordinate.z)
        nearby_indices = tree.query_ball_point(
            coordinate,
            max_radius + clash_tolerance_angstrom,
        )
        if not _point_clashes(
            point.coordinate,
            protein_atoms,
            nearby_indices,
            clash_tolerance_angstrom,
        ):
            retained.append(point)
    return StericFilterResult(
        retained_points=retained,
        removed_count=len(points) - len(retained),
    )


def _point_clashes(
    point: AtomCoordinate,
    atoms: list[AtomCoordinate],
    atom_indices: list[int],
    tolerance: float,
) -> bool:
    for index in atom_indices:
        atom = atoms[index]
        radius = max(0.0, _vdw_radius(atom) - tolerance)
        squared_distance = (
            ((point.x - atom.x) ** 2)
            + ((point.y - atom.y) ** 2)
            + ((point.z - atom.z) ** 2)
        )
        if squared_distance <= radius**2:
            return True
    return False


def _vdw_radius(atom: AtomCoordinate) -> float:
    element = (atom.element or "").strip().upper()
    return VDW_RADII.get(element, DEFAULT_VDW_RADIUS)


def _no_protein_atom_warning() -> WarningRecord:
    return WarningRecord(
        code="no_protein_atoms_for_steric_filter",
        message="steric clash filtering received no protein heavy atoms",
    )
