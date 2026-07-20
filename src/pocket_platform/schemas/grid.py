"""Schemas for final alpha-sphere-derived grid pockets."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from pocket_platform.schemas.common import AtomCoordinate, FileArtifact


class SelectedPocketReference(BaseModel):
    """Source identity for a selected merged or unmerged pocket grid.

    This reference stores provenance and stable identifiers only. Resolved atoms
    and alpha spheres are passed explicitly to grid-generation adapters.
    """

    kind: Literal["unmerged", "merged"]
    selected_result_id: str = Field(min_length=1)
    source_component_ids: list[str] = Field(min_length=1)
    chain_ids: list[str] = Field(default_factory=list)
    source_files: list[FileArtifact] = Field(default_factory=list)
    provenance: str | None = None

    @model_validator(mode="after")
    def validate_source_contract(self) -> SelectedPocketReference:
        """Validate selected-pocket reference cardinality and deterministic IDs."""

        if any(not item.strip() for item in self.source_component_ids):
            msg = "source_component_ids must contain non-empty IDs"
            raise ValueError(msg)
        if not self.selected_result_id.strip():
            msg = "selected_result_id must be non-empty"
            raise ValueError(msg)
        if self.kind == "unmerged" and len(self.source_component_ids) != 1:
            msg = "unmerged selected pocket references require exactly one component ID"
            raise ValueError(msg)
        return self

    @field_validator("source_component_ids", "chain_ids")
    @classmethod
    def sort_unique_ids(cls, value: list[str]) -> list[str]:
        """Store unordered identifiers deterministically without duplicates."""

        return sorted(dict.fromkeys(value))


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
    source_pocket: SelectedPocketReference
    points: list[GridPoint]
    grid_artifact: FileArtifact
    removed_by_convex_hull: int = Field(default=0, ge=0)
    removed_by_protein_clash: int = Field(default=0, ge=0)
    information_type: str = "final_grid_pocket"

    @field_validator("source_pocket", mode="before")
    @classmethod
    def migrate_legacy_merged_source(cls, value: Any) -> Any:
        """Migrate legacy serialized MergedPocket source payloads when explicit."""

        if not isinstance(value, dict) or "merged_id" not in value:
            return value
        components = value.get("component_candidates")
        if not isinstance(components, list) or not components:
            return value
        component_ids: list[str] = []
        chain_ids: list[str] = []
        source_files: list[Any] = []
        for component in components:
            if not isinstance(component, dict):
                return value
            candidate_id = component.get("candidate_id")
            if not isinstance(candidate_id, str) or not candidate_id:
                return value
            component_ids.append(candidate_id)
            residues = component.get("residues", [])
            if isinstance(residues, list):
                chain_ids.extend(
                    residue["chain_id"]
                    for residue in residues
                    if isinstance(residue, dict)
                    and isinstance(residue.get("chain_id"), str)
                    and residue.get("chain_id")
                )
            pocket_atom_file = component.get("pocket_atom_file")
            if isinstance(pocket_atom_file, dict):
                source_files.append(pocket_atom_file)
            component_sources = component.get("source_files", [])
            if isinstance(component_sources, list):
                source_files.extend(
                    item for item in component_sources if isinstance(item, dict)
                )
        return {
            "kind": "merged",
            "selected_result_id": value["merged_id"],
            "source_component_ids": component_ids,
            "chain_ids": chain_ids,
            "source_files": source_files,
            "provenance": "legacy_merged_pocket_source_migrated",
        }
