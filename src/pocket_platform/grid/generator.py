"""Generate and refine regular 3D grids from selected Fpocket alpha spheres."""

from __future__ import annotations

import math
from pathlib import Path

from pydantic import BaseModel, Field

from pocket_platform.config import GridSettings
from pocket_platform.grid.convex_hull import filter_points_by_convex_hull
from pocket_platform.grid.steric_filter import filter_steric_clashes
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, WarningRecord
from pocket_platform.schemas.fpocket import AlphaSphere
from pocket_platform.schemas.grid import GridGenerationResult, GridPoint, GridSpecification
from pocket_platform.schemas.matching import MergedPocket


class GridBoundingBox(BaseModel):
    """Axis-aligned bounding box used before alpha-sphere filtering."""

    min_x: float
    max_x: float
    min_y: float
    max_y: float
    min_z: float
    max_z: float


class GridGenerationAudit(BaseModel):
    """Grid generation result plus auditable intermediate counts."""

    result: GridGenerationResult
    raw_grid_point_count: int = Field(ge=0)
    sphere_filtered_count: int = Field(ge=0)
    hull_filtered_count: int = Field(ge=0)
    final_point_count: int = Field(ge=0)
    approximate_volume_angstrom3: float = Field(ge=0.0)
    bounding_box: GridBoundingBox
    warnings: list[WarningRecord] = Field(default_factory=list)


def generate_pocket_grid(
    *,
    grid_id: str,
    source_pocket: MergedPocket,
    alpha_spheres: list[AlphaSphere],
    pocket_heavy_atoms: list[AtomCoordinate],
    protein_heavy_atoms: list[AtomCoordinate],
    settings: GridSettings,
) -> GridGenerationAudit:
    """Generate a final pocket grid from selected alpha spheres and filters."""

    if settings.grid_spacing_angstrom <= 0.0:
        msg = "grid spacing must be greater than zero"
        raise ValueError(msg)
    if not alpha_spheres:
        msg = "at least one selected alpha sphere is required"
        raise ValueError(msg)

    bounding_box = build_bounding_box(alpha_spheres, pocket_heavy_atoms)
    raw_count = estimate_grid_point_count(bounding_box, settings.grid_spacing_angstrom)
    if raw_count > settings.maximum_grid_points:
        msg = (
            f"grid would allocate {raw_count} points, exceeding maximum "
            f"{settings.maximum_grid_points}"
        )
        raise ValueError(msg)

    raw_points = _regular_grid_points(bounding_box, settings.grid_spacing_angstrom)
    sphere_points = filter_points_inside_alpha_spheres(raw_points, alpha_spheres)
    warnings: list[WarningRecord] = []
    hull_points = sphere_points
    removed_by_hull = 0
    if settings.convex_hull_enabled:
        hull_result = filter_points_by_convex_hull(
            points=sphere_points,
            hull_atoms=pocket_heavy_atoms,
        )
        hull_points = hull_result.retained_points
        removed_by_hull = hull_result.removed_count
        warnings.extend(hull_result.warnings)

    final_points = hull_points
    removed_by_clash = 0
    if settings.van_der_waals_clash_filtering_enabled:
        steric_result = filter_steric_clashes(
            points=hull_points,
            protein_atoms=protein_heavy_atoms,
            clash_tolerance_angstrom=settings.clash_tolerance_angstrom,
        )
        final_points = steric_result.retained_points
        removed_by_clash = steric_result.removed_count
        warnings.extend(steric_result.warnings)

    specification = GridSpecification(
        spacing_angstrom=settings.grid_spacing_angstrom,
        apply_convex_hull_filter=settings.convex_hull_enabled,
        apply_protein_clash_filter=settings.van_der_waals_clash_filtering_enabled,
        clash_radius_policy="van_der_waals",
    )
    artifact = FileArtifact(
        path=Path("grid") / f"{grid_id}.xyz",
        artifact_type="xyz",
        provenance="planned grid export",
        artifact_id=f"grid:{grid_id}:xyz",
        generated_by="pocket_platform.grid",
    )
    return GridGenerationAudit(
        result=GridGenerationResult(
            grid_id=grid_id,
            specification=specification,
            source_pocket=source_pocket,
            points=final_points,
            grid_artifact=artifact,
            removed_by_convex_hull=removed_by_hull,
            removed_by_protein_clash=removed_by_clash,
        ),
        raw_grid_point_count=raw_count,
        sphere_filtered_count=len(sphere_points),
        hull_filtered_count=len(hull_points),
        final_point_count=len(final_points),
        approximate_volume_angstrom3=len(final_points) * (settings.grid_spacing_angstrom**3),
        bounding_box=bounding_box,
        warnings=warnings,
    )


def build_bounding_box(
    alpha_spheres: list[AlphaSphere],
    pocket_heavy_atoms: list[AtomCoordinate],
) -> GridBoundingBox:
    """Build a bounding box from selected alpha spheres and pocket atoms."""

    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    for sphere in alpha_spheres:
        xs.extend(
            [sphere.center.x - sphere.radius_angstrom, sphere.center.x + sphere.radius_angstrom]
        )
        ys.extend(
            [sphere.center.y - sphere.radius_angstrom, sphere.center.y + sphere.radius_angstrom]
        )
        zs.extend(
            [sphere.center.z - sphere.radius_angstrom, sphere.center.z + sphere.radius_angstrom]
        )
    for atom in pocket_heavy_atoms:
        xs.append(atom.x)
        ys.append(atom.y)
        zs.append(atom.z)
    return GridBoundingBox(
        min_x=min(xs),
        max_x=max(xs),
        min_y=min(ys),
        max_y=max(ys),
        min_z=min(zs),
        max_z=max(zs),
    )


def estimate_grid_point_count(bounding_box: GridBoundingBox, spacing: float) -> int:
    """Estimate regular-grid point count before allocation."""

    if spacing <= 0.0:
        msg = "grid spacing must be greater than zero"
        raise ValueError(msg)
    return (
        _axis_count(bounding_box.min_x, bounding_box.max_x, spacing)
        * _axis_count(bounding_box.min_y, bounding_box.max_y, spacing)
        * _axis_count(bounding_box.min_z, bounding_box.max_z, spacing)
    )


def filter_points_inside_alpha_spheres(
    points: list[GridPoint],
    alpha_spheres: list[AlphaSphere],
) -> list[GridPoint]:
    """Retain grid points inside at least one selected alpha sphere."""

    retained: list[GridPoint] = []
    ordered_spheres = sorted(alpha_spheres, key=lambda sphere: sphere.sphere_id)
    for point in points:
        containing_sphere_id = _containing_alpha_sphere_id(point.coordinate, ordered_spheres)
        if containing_sphere_id is not None:
            retained.append(
                GridPoint(
                    coordinate=point.coordinate,
                    source_alpha_sphere_id=containing_sphere_id,
                )
            )
    return retained


def _regular_grid_points(bounding_box: GridBoundingBox, spacing: float) -> list[GridPoint]:
    return [
        GridPoint(coordinate=AtomCoordinate(x=x, y=y, z=z, atom_name="GP"))
        for x in _axis_values(bounding_box.min_x, bounding_box.max_x, spacing)
        for y in _axis_values(bounding_box.min_y, bounding_box.max_y, spacing)
        for z in _axis_values(bounding_box.min_z, bounding_box.max_z, spacing)
    ]


def _axis_values(minimum: float, maximum: float, spacing: float) -> list[float]:
    count = _axis_count(minimum, maximum, spacing)
    return [round(minimum + index * spacing, 10) for index in range(count)]


def _axis_count(minimum: float, maximum: float, spacing: float) -> int:
    return int(math.floor(((maximum - minimum) / spacing) + 1e-9)) + 1


def _containing_alpha_sphere_id(
    coordinate: AtomCoordinate,
    alpha_spheres: list[AlphaSphere],
) -> str | None:
    for sphere in alpha_spheres:
        squared_distance = (
            ((coordinate.x - sphere.center.x) ** 2)
            + ((coordinate.y - sphere.center.y) ** 2)
            + ((coordinate.z - sphere.center.z) ** 2)
        )
        if squared_distance <= (sphere.radius_angstrom**2) + 1e-9:
            return sphere.sphere_id
    return None
