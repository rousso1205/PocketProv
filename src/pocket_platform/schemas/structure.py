"""Schemas for parsed protein structures."""

from __future__ import annotations

from pydantic import BaseModel, Field

from pocket_platform.schemas.common import AtomCoordinate, ResidueIdentity


class StructureMetadata(BaseModel):
    """Metadata for an input PDB or mmCIF structure."""

    structure_id: str | None = None
    file_format: str
    title: str | None = None
    source_artifact_id: str


class ChainSequence(BaseModel):
    """A protein chain sequence parsed from the structure."""

    chain_id: str
    sequence: str
    is_equivalent_to: list[str] = Field(default_factory=list)


class StructureResidue(BaseModel):
    """Residue parsed from a structure with coordinate and standardness metadata."""

    identity: ResidueIdentity
    representative_coordinate: AtomCoordinate | None = None
    atom_count: int = Field(ge=0)
    is_missing_coordinates: bool = False


class ProteinStructureSummary(BaseModel):
    """Structure-level summary consumed by mapping and geometry modules."""

    metadata: StructureMetadata
    chains: list[ChainSequence]
    residues: list[StructureResidue]
    hetero_compounds: list[HeteroCompound] = Field(default_factory=list)


class HeteroCompound(BaseModel):
    """Non-protein compound observed in a structure."""

    compound_id: str
    residue_name: str
    chain_id: str | None = None
    residue_number: int | None = None
    atom_count: int = Field(ge=0)
    role: str | None = None
