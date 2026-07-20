from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from pydantic import BaseModel, Field


@dataclass(frozen=True)
class StructureResidue:
    chain_id: str
    residue_name: str
    residue_number: int
    insertion_code: str
    center: np.ndarray

    @property
    def label(self) -> str:
        suffix = self.insertion_code.strip()
        return f"{self.chain_id}:{self.residue_name}{self.residue_number}{suffix}"


@dataclass(frozen=True)
class ParsedStructure:
    pdb_id: str | None
    chains: dict[str, int]
    residues: list[StructureResidue]


class ResidueMention(BaseModel):
    residue_name: str = Field(description="Three-letter residue code")
    residue_number: int
    chain_id: str | None = None
    source: str
    evidence: str
    source_notation: str | None = None
    attributed_target: str | None = None
    target_attribution_confidence: float = 0.5
    confidence: float = 0.65

    @property
    def key_without_chain(self) -> tuple[str, int]:
        return (self.residue_name.upper(), self.residue_number)


class RejectedResidue(BaseModel):
    source_notation: str
    residue_name: str
    residue_number: int
    chain_id: str | None = None
    source: str
    evidence: str
    attributed_target: str | None = None
    rejection_reason: str


class ResidueExtractionResult(BaseModel):
    retained_residues: list[ResidueMention]
    rejected_residues: list[RejectedResidue]


class ResidueMappingRecord(BaseModel):
    source_notation: str
    source_evidence: str
    mapped_chain: str | None
    mapped_residue_name: str | None
    mapped_residue_number: int | None
    mapping_method: str
    mapping_confidence: float
    ambiguity: str | None = None
    unmatched_reason: str | None = None


@dataclass
class CandidatePocket:
    pocket_id: int
    residues: list[StructureResidue]
    center: np.ndarray
    radius_angstrom: float
    fpocket_score: float | None = None
    druggability_score: float | None = None
    volume: float | None = None
    alpha_sphere_count: int | None = None
    pocket_atom_file: str | None = None
    component_ids: list[int] = field(default_factory=list)
    literature_overlap: float = 0.0
    literature_recall: float = 0.0
    candidate_precision: float = 0.0
    jaccard_similarity: float = 0.0
    mean_residue_to_pocket_distance: float | None = None
    final_score: float = 0.0
    matched_mentions: list[ResidueMention] = field(default_factory=list)
    matched_residues: list[StructureResidue] = field(default_factory=list)

    def to_row(self) -> dict[str, object]:
        return {
            "pocket_id": self.pocket_id,
            "components": "+".join(str(item) for item in self.component_ids) or str(self.pocket_id),
            "residue_count": len(self.residues),
            "matched_residues": ", ".join(r.label for r in self.matched_residues),
            "literature_recall": round(self.literature_recall, 3),
            "candidate_precision": round(self.candidate_precision, 3),
            "jaccard_similarity": round(self.jaccard_similarity, 3),
            "mean_residue_to_pocket_distance": (
                round(self.mean_residue_to_pocket_distance, 2)
                if self.mean_residue_to_pocket_distance is not None
                else None
            ),
            "literature_overlap": round(self.literature_overlap, 3),
            "final_score": round(self.final_score, 3),
            "fpocket_score": self.fpocket_score,
            "druggability_score": self.druggability_score,
            "volume": self.volume,
            "alpha_sphere_count": self.alpha_sphere_count,
            "pocket_atom_file": self.pocket_atom_file,
            "center_x": round(float(self.center[0]), 2),
            "center_y": round(float(self.center[1]), 2),
            "center_z": round(float(self.center[2]), 2),
            "radius_angstrom": round(self.radius_angstrom, 2),
        }
