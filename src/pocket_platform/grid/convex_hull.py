"""Convex-hull filtering for alpha-sphere-derived pocket grids."""

from __future__ import annotations

import importlib
from typing import Any

from pydantic import BaseModel, Field

from pocket_platform.schemas.common import AtomCoordinate, WarningRecord
from pocket_platform.schemas.grid import GridPoint


class ConvexHullFilterResult(BaseModel):
    """Auditable convex-hull filtering result."""

    retained_points: list[GridPoint]
    removed_count: int = Field(ge=0)
    warnings: list[WarningRecord] = Field(default_factory=list)
    fallback_used: bool = False


def filter_points_by_convex_hull(
    *,
    points: list[GridPoint],
    hull_atoms: list[AtomCoordinate],
    tolerance: float = 1e-9,
) -> ConvexHullFilterResult:
    """Retain grid points inside the convex hull of pocket heavy atoms."""

    if len(hull_atoms) < 4:
        return ConvexHullFilterResult(
            retained_points=points,
            removed_count=0,
            warnings=[
                WarningRecord(
                    code="insufficient_convex_hull_atoms",
                    message="convex hull requires at least four non-coplanar pocket atoms",
                )
            ],
            fallback_used=True,
        )

    spatial: Any = importlib.import_module("scipy.spatial")
    atom_array = [[atom.x, atom.y, atom.z] for atom in hull_atoms]
    try:
        hull = spatial.ConvexHull(atom_array)
    except Exception as error:
        if not isinstance(error, spatial.QhullError):
            raise
        return ConvexHullFilterResult(
            retained_points=points,
            removed_count=0,
            warnings=[
                WarningRecord(
                    code="convex_hull_failed",
                    message=f"convex hull filtering fallback used: {error.__class__.__name__}",
                )
            ],
            fallback_used=True,
        )

    retained: list[GridPoint] = []
    for point in points:
        coordinates = [point.coordinate.x, point.coordinate.y, point.coordinate.z]
        signed_distances = [
            _plane_distance(equation, coordinates) for equation in hull.equations
        ]
        if all(distance <= tolerance for distance in signed_distances):
            retained.append(point)
    return ConvexHullFilterResult(
        retained_points=retained,
        removed_count=len(points) - len(retained),
    )


def _plane_distance(equation: Any, coordinate: list[float]) -> float:
    return float(
        equation[0] * coordinate[0]
        + equation[1] * coordinate[1]
        + equation[2] * coordinate[2]
        + equation[3]
    )
