"""Match mapped literature-defined pockets to parsed Fpocket candidates."""

from __future__ import annotations

from statistics import median

from pydantic import BaseModel, Field

from pocket_platform.config import PocketMatchingSettings
from pocket_platform.matching.residue_contact import (
    ResidueContactAudit,
    calculate_residue_contact,
    identity_key,
)
from pocket_platform.schemas.common import AtomCoordinate, WarningRecord
from pocket_platform.schemas.fpocket import FpocketCandidate
from pocket_platform.schemas.literature import ExtractedLiteraturePocket
from pocket_platform.schemas.mapping import (
    CandidateResidueMapping,
    InterfacePocketMapping,
    ResolvedResidueMapping,
)
from pocket_platform.schemas.matching import (
    PocketMatchMetrics,
    PocketMatchResult,
)
from pocket_platform.structure.parser import ParsedResidueRecord, StructureParseResult


class CandidatePocketMatchAudit(BaseModel):
    """Accepted or rejected Fpocket candidate match with detailed metrics."""

    match_result: PocketMatchResult
    accepted: bool
    rejection_reason: str | None = None
    residue_audits: list[ResidueContactAudit] = Field(default_factory=list)
    median_residue_to_pocket_distance_angstrom: float | None = Field(default=None, ge=0.0)
    maximum_residue_to_pocket_distance_angstrom: float | None = Field(default=None, ge=0.0)
    evidence_completeness: float = Field(ge=0.0, le=1.0)
    mapping_quality: float = Field(ge=0.0, le=1.0)
    unmatched_source_notations: list[str] = Field(default_factory=list)


class PocketMatchingResult(BaseModel):
    """Complete candidate matching result before ranking or merging."""

    accepted_candidates: list[CandidatePocketMatchAudit] = Field(default_factory=list)
    rejected_candidates: list[CandidatePocketMatchAudit] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)


class PocketMatcher:
    """Evaluate one literature-defined pocket against parsed Fpocket candidates."""

    def __init__(self, settings: PocketMatchingSettings) -> None:
        self.settings = settings

    def match(
        self,
        *,
        literature_pocket: ExtractedLiteraturePocket,
        residue_mappings: list[ResolvedResidueMapping],
        structure: StructureParseResult,
        fpocket_candidates: list[FpocketCandidate],
    ) -> PocketMatchingResult:
        """Match one refined literature pocket to Fpocket candidates using alpha spheres."""

        heavy_atoms_by_residue = _heavy_atoms_by_residue(structure.residue_records)
        mapping_candidates = _candidate_mappings_for_pocket(literature_pocket, residue_mappings)
        denominator_ids = sorted(
            {mapping.source_mention.mention_id for mapping in mapping_candidates}
        )
        warnings: list[WarningRecord] = []
        if not denominator_ids:
            warnings.append(
                WarningRecord(
                    code="zero_literature_residue_denominator",
                    message="no mapped literature residues available for pocket matching",
                    related_id=literature_pocket.pocket_id,
                )
            )

        accepted: list[CandidatePocketMatchAudit] = []
        rejected: list[CandidatePocketMatchAudit] = []
        interface_mapping = InterfacePocketMapping(
            literature_pocket=literature_pocket,
            clusters=[],
            participating_chains=sorted(
                {mapping.mapped_residue.chain_id or "" for mapping in mapping_candidates}
            ),
            is_resolved=True,
        )
        for candidate in sorted(fpocket_candidates, key=lambda item: item.candidate_id):
            audit = self._match_candidate(
                literature_pocket=literature_pocket,
                mapping_candidates=mapping_candidates,
                heavy_atoms_by_residue=heavy_atoms_by_residue,
                candidate=candidate,
                denominator_ids=denominator_ids,
                interface_mapping=interface_mapping,
            )
            if audit.accepted:
                accepted.append(audit)
            else:
                rejected.append(audit)
        return PocketMatchingResult(
            accepted_candidates=accepted,
            rejected_candidates=rejected,
            warnings=warnings,
        )

    def _match_candidate(
        self,
        *,
        literature_pocket: ExtractedLiteraturePocket,
        mapping_candidates: list[CandidateResidueMapping],
        heavy_atoms_by_residue: dict[tuple[str | None, str, int, str | None], list[AtomCoordinate]],
        candidate: FpocketCandidate,
        denominator_ids: list[str],
        interface_mapping: InterfacePocketMapping,
    ) -> CandidatePocketMatchAudit:
        residue_audits: list[ResidueContactAudit] = []
        for mapping in mapping_candidates:
            heavy_atoms = heavy_atoms_by_residue.get(identity_key(mapping.mapped_residue), [])
            residue_audits.append(
                calculate_residue_contact(
                    mapping=mapping,
                    heavy_atoms=heavy_atoms,
                    candidate=candidate,
                    settings=self.settings,
                )
            )

        matched_audits = [audit for audit in residue_audits if audit.is_match]
        matched_count = len({audit.source_mention_id for audit in matched_audits})
        denominator = len(denominator_ids)
        recall = 0.0 if denominator == 0 else min(1.0, matched_count / denominator)
        candidate_residue_keys = {identity_key(residue) for residue in candidate.residues}
        matched_residue_keys = {identity_key(audit.contact.residue) for audit in matched_audits}
        precision = (
            0.0
            if not candidate_residue_keys
            else len(candidate_residue_keys & matched_residue_keys) / len(candidate_residue_keys)
        )
        literature_residue_keys = {
            identity_key(mapping.mapped_residue) for mapping in mapping_candidates
        }
        union = literature_residue_keys | candidate_residue_keys
        jaccard = (
            0.0
            if not union
            else len(literature_residue_keys & candidate_residue_keys) / len(union)
        )
        distances = [
            audit.contact.minimum_distance_angstrom
            for audit in residue_audits
            if audit.contact.minimum_distance_angstrom is not None
        ]
        mean_distance = sum(distances) / len(distances) if distances else None
        median_distance = float(median(distances)) if distances else None
        maximum_distance = max(distances) if distances else None
        mapping_quality = (
            sum(mapping.confidence for mapping in mapping_candidates) / len(mapping_candidates)
            if mapping_candidates
            else 0.0
        )
        evidence_completeness = (
            sum(1 for mapping in mapping_candidates if mapping.source_mention.evidence.text)
            / len(mapping_candidates)
            if mapping_candidates
            else 0.0
        )
        metrics = PocketMatchMetrics(
            literature_recall=recall,
            candidate_precision=precision,
            jaccard_similarity=jaccard,
            mean_residue_to_pocket_distance_angstrom=mean_distance,
            ranking_score=None,
            literature_residue_denominator=denominator,
            matched_literature_residue_count=matched_count,
            denominator_basis="successfully_mapped_residues",
            denominator_source_ids=denominator_ids,
        )
        contacts = [audit.contact for audit in matched_audits]
        warnings = _candidate_warnings(candidate, residue_audits)
        match_result = PocketMatchResult(
            match_id=f"{literature_pocket.pocket_id}:{candidate.candidate_id}",
            interface_mapping=interface_mapping,
            fpocket_candidate=candidate,
            contacts=contacts,
            metrics=metrics,
            warnings=warnings,
        )
        unmatched = [
            audit.source_notation for audit in residue_audits if not audit.is_match
        ]
        rejection_reason = _rejection_reason(
            metrics=metrics,
            maximum_distance=maximum_distance,
            jaccard_threshold=self.settings.pocket_jaccard_threshold,
            maximum_allowed_distance=self.settings.maximum_residue_to_pocket_distance_angstrom,
        )
        return CandidatePocketMatchAudit(
            match_result=match_result,
            accepted=rejection_reason is None,
            rejection_reason=rejection_reason,
            residue_audits=residue_audits,
            median_residue_to_pocket_distance_angstrom=median_distance,
            maximum_residue_to_pocket_distance_angstrom=maximum_distance,
            evidence_completeness=evidence_completeness,
            mapping_quality=mapping_quality,
            unmatched_source_notations=unmatched,
        )


def _candidate_mappings_for_pocket(
    literature_pocket: ExtractedLiteraturePocket,
    residue_mappings: list[ResolvedResidueMapping],
) -> list[CandidateResidueMapping]:
    pocket_mention_ids = {mention.mention_id for mention in literature_pocket.residue_mentions}
    candidates: list[CandidateResidueMapping] = []
    seen: set[str] = set()
    for resolved in residue_mappings:
        if resolved.source_mention.mention_id not in pocket_mention_ids:
            continue
        for candidate in resolved.candidates:
            key = (
                f"{candidate.source_mention.mention_id}:"
                f"{candidate.mapped_residue.chain_id or ''}:"
                f"{candidate.mapped_residue.residue_name}:"
                f"{candidate.mapped_residue.residue_number}:"
                f"{candidate.mapped_residue.insertion_code or ''}"
            )
            if key in seen:
                continue
            seen.add(key)
            candidates.append(candidate)
    return sorted(
        candidates,
        key=lambda item: (
            item.source_mention.mention_id,
            item.mapped_residue.chain_id or "",
            item.mapped_residue.residue_number,
            item.mapped_residue.insertion_code or "",
        ),
    )


def _heavy_atoms_by_residue(
    records: list[ParsedResidueRecord],
) -> dict[tuple[str | None, str, int, str | None], list[AtomCoordinate]]:
    return {identity_key(record.identity): record.heavy_atom_coordinates for record in records}


def _candidate_warnings(
    candidate: FpocketCandidate,
    residue_audits: list[ResidueContactAudit],
) -> list[WarningRecord]:
    warnings: list[WarningRecord] = []
    if not candidate.alpha_spheres:
        warnings.append(
            WarningRecord(
                code="candidate_has_no_alpha_spheres",
                message=f"Fpocket candidate has no alpha spheres: {candidate.candidate_id}",
                related_id=candidate.candidate_id,
            )
        )
    for audit in residue_audits:
        if audit.rejection_reason:
            warnings.append(
                WarningRecord(
                    code="unmatched_literature_residue",
                    message=(
                        f"{audit.source_notation} did not match {candidate.candidate_id}: "
                        f"{audit.rejection_reason}"
                    ),
                    related_id=candidate.candidate_id,
                )
            )
    return warnings


def _rejection_reason(
    *,
    metrics: PocketMatchMetrics,
    maximum_distance: float | None,
    jaccard_threshold: float,
    maximum_allowed_distance: float,
) -> str | None:
    if metrics.literature_residue_denominator == 0:
        return "zero_literature_residue_denominator"
    if metrics.matched_literature_residue_count == 0:
        return "no_matching_literature_residues"
    if metrics.jaccard_similarity is not None and metrics.jaccard_similarity < jaccard_threshold:
        return "jaccard_below_threshold"
    if maximum_distance is not None and maximum_distance > maximum_allowed_distance:
        return "residue_to_pocket_distance_above_threshold"
    return None
