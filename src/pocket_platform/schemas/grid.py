"""Schemas for final alpha-sphere-derived grid pockets."""

from __future__ import annotations

from pydantic import BaseModel, Field

from pocket_platform.schemas.common import AtomCoordinate, FileArtifact
from pocket_platform.schemas.matching import MergedPocket


class GridSpecification(BaseModel):
    """Configuration for alpha-sphere grid generation and refinement."""

    spacing_angstrom: float = Field(default=1.5, gt=0.0)
    apply_convex_hull_filter: bool = True
    apply_protein_clash_filter: bool = True
    clash_radius_policy: str = "van_der_waals"


class GridPoint(BaseModel):
    """One retained point in the final pocket grid."""

    coordinate: AtomCoordinate
    source_alpha_sphere_id: str | None = None
    is_retained: bool = True
    filtered_reason: str | None = None


class GridGenerationResult(BaseModel):
    """Final grid pocket generated from selected Fpocket alpha spheres."""

    grid_id: str
    specification: GridSpecification
    source_pocket: MergedPocket
    points: list[GridPoint]
    grid_artifact: FileArtifact
    removed_by_convex_hull: int = Field(default=0, ge=0)
    removed_by_protein_clash: int = Field(default=0, ge=0)
    information_type: str = "final_grid_pocket"
