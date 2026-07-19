"""Residue heavy-atom contact calculations against Fpocket alpha spheres."""

from __future__ import annotations

import math

from pydantic import BaseModel, Field

from pocket_platform.config import PocketMatchingSettings
from pocket_platform.schemas.common import AtomCoordinate, ResidueIdentity
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate
from pocket_platform.schemas.mapping import CandidateResidueMapping
from pocket_platform.schemas.matching import ResiduePocketContact


class ResidueContactAudit(BaseModel):
    """Auditable residue-to-candidate contact calculation."""

    contact: ResiduePocketContact
    source_mention_id: str
    source_notation: str
    mapping_confidence: float = Field(ge=0.0, le=1.0)
    evidence_text: str
    heavy_atom_count: int = Field(ge=0)
    contacting_heavy_atom_count: int = Field(ge=0)
    contacting_alpha_sphere_ids: list[str] = Field(default_factory=list)
    all_atom_distances_angstrom: list[float] = Field(default_factory=list)
    is_match: bool
    rejection_reason: str | None = None


def calculate_residue_contact(
    *,
    mapping: CandidateResidueMapping,
    heavy_atoms: list[AtomCoordinate],
    candidate: FpocketCandidate,
    settings: PocketMatchingSettings,
) -> ResidueContactAudit:
    """Measure all heavy-atom to alpha-sphere contacts for one mapped residue."""

    if not candidate.alpha_spheres:
        return _empty_contact(
            mapping=mapping,
            candidate_id=candidate.candidate_id,
            reason="candidate_has_no_alpha_spheres",
        )
    if not heavy_atoms:
        return _empty_contact(
            mapping=mapping,
            candidate_id=candidate.candidate_id,
            reason="mapped_residue_has_no_heavy_atoms",
        )

    atom_min_distances: list[float] = []
    contacting_sphere_ids: set[str] = set()
    contacting_atoms = 0
    for atom in heavy_atoms:
        distances = [
            _distance_to_sphere_surface(atom, sphere)
            for sphere in candidate.alpha_spheres
        ]
        minimum_distance = min(distances)
        atom_min_distances.append(minimum_distance)
        if minimum_distance <= settings.residue_atom_contact_distance_angstrom:
            contacting_atoms += 1
            for sphere, distance in zip(candidate.alpha_spheres, distances, strict=True):
                if distance <= settings.residue_atom_contact_distance_angstrom:
                    contacting_sphere_ids.add(sphere.sphere_id)

    contact_fraction = contacting_atoms / len(heavy_atoms)
    minimum_distance = min(atom_min_distances)
    is_match = (
        contact_fraction >= settings.residue_contact_fraction
        and minimum_distance <= settings.residue_atom_contact_distance_angstrom
    )
    rejection_reason = None
    if not is_match:
        rejection_reason = (
            "contact_fraction_below_threshold"
            if contact_fraction < settings.residue_contact_fraction
            else "minimum_distance_above_threshold"
        )
    return ResidueContactAudit(
        contact=ResiduePocketContact(
            residue=mapping.mapped_residue,
            candidate_id=candidate.candidate_id,
            contact_fraction=contact_fraction,
            minimum_distance_angstrom=minimum_distance,
        ),
        source_mention_id=mapping.source_mention.mention_id,
        source_notation=mapping.source_mention.source_notation,
        mapping_confidence=mapping.confidence,
        evidence_text=mapping.source_mention.evidence.text,
        heavy_atom_count=len(heavy_atoms),
        contacting_heavy_atom_count=contacting_atoms,
        contacting_alpha_sphere_ids=sorted(contacting_sphere_ids),
        all_atom_distances_angstrom=atom_min_distances,
        is_match=is_match,
        rejection_reason=rejection_reason,
    )


def identity_key(identity: ResidueIdentity) -> tuple[str | None, str, int, str | None]:
    """Return the full residue identity key used across matching modules."""

    return (
        identity.chain_id,
        identity.residue_name,
        identity.residue_number,
        identity.insertion_code,
    )


def _distance_to_sphere_surface(atom: AtomCoordinate, sphere: AlphaSphere) -> float:
    center_distance = math.sqrt(
        ((atom.x - sphere.center.x) ** 2)
        + ((atom.y - sphere.center.y) ** 2)
        + ((atom.z - sphere.center.z) ** 2)
    )
    return max(0.0, center_distance - sphere.radius_angstrom)


def _empty_contact(
    *,
    mapping: CandidateResidueMapping,
    candidate_id: str,
    reason: str,
) -> ResidueContactAudit:
    return ResidueContactAudit(
        contact=ResiduePocketContact(
            residue=mapping.mapped_residue,
            candidate_id=candidate_id,
            contact_fraction=0.0,
            minimum_distance_angstrom=None,
        ),
        source_mention_id=mapping.source_mention.mention_id,
        source_notation=mapping.source_mention.source_notation,
        mapping_confidence=mapping.confidence,
        evidence_text=mapping.source_mention.evidence.text,
        heavy_atom_count=0,
        contacting_heavy_atom_count=0,
        is_match=False,
        rejection_reason=reason,
    )
