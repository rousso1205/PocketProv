"""Schemas for sequence, chain, residue, and spatial mapping."""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from pocket_platform.schemas.common import (
    AtomCoordinate,
    Confidence,
    ResidueIdentity,
    WarningRecord,
)
from pocket_platform.schemas.literature import ExtractedLiteraturePocket, ExtractedResidueMention


class SequenceAlignmentSummary(BaseModel):
    """Summary of sequence correspondence between literature target and structure chain."""

    target_sequence_id: str
    chain_id: str
    sequence_identity: Confidence
    coverage: Confidence
    gaps: int = Field(ge=0)
    method: str


class CandidateResidueMapping(BaseModel):
    """One possible mapping from a literature residue to a structure residue."""

    source_mention: ExtractedResidueMention
    mapped_residue: ResidueIdentity
    alignment: SequenceAlignmentSummary
    confidence: Confidence
    method: str


class ResolvedResidueMapping(BaseModel):
    """Residue mapping result preserving all candidates and ambiguity."""

    source_mention: ExtractedResidueMention
    candidates: list[CandidateResidueMapping] = Field(min_length=1)
    selected_candidate: CandidateResidueMapping | None = None
    is_ambiguous: bool = False
    ambiguity_reason: str | None = None

    @model_validator(mode="after")
    def ambiguous_mappings_must_preserve_candidates(self) -> ResolvedResidueMapping:
        """Ensure ambiguity does not erase compatible chain candidates."""

        if self.is_ambiguous and len(self.candidates) < 2:
            msg = "ambiguous mappings must preserve at least two candidates"
            raise ValueError(msg)
        if self.is_ambiguous and not self.ambiguity_reason:
            msg = "ambiguous mappings must include ambiguity_reason"
            raise ValueError(msg)
        if self.is_ambiguous and self.selected_candidate is not None:
            msg = "ambiguous mappings must not silently select a candidate"
            raise ValueError(msg)
        if not self.is_ambiguous and self.selected_candidate is not None:
            if self.selected_candidate not in self.candidates:
                msg = "selected_candidate must be present in candidates"
                raise ValueError(msg)
        return self


class SpatialResidueCluster(BaseModel):
    """Spatial cluster of mapped residues after chain mapping."""

    cluster_id: str
    mapped_residues: list[ResolvedResidueMapping]
    centroid: AtomCoordinate | None = None
    method: str
    is_interface_cluster: bool = False
    chain_ids: list[str] = Field(default_factory=list)


class InterfacePocketMapping(BaseModel):
    """Mapping record for a pocket formed across one or more chains."""

    literature_pocket: ExtractedLiteraturePocket
    clusters: list[SpatialResidueCluster]
    participating_chains: list[str]
    is_resolved: bool
    warnings: list[WarningRecord] = Field(default_factory=list)


class MappingResult(BaseModel):
    """Complete mapping result for a literature extraction batch."""

    alignments: list[SequenceAlignmentSummary] = Field(default_factory=list)
    residue_mappings: list[ResolvedResidueMapping] = Field(default_factory=list)
    spatial_clusters: list[SpatialResidueCluster] = Field(default_factory=list)
    interface_mappings: list[InterfacePocketMapping] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)
