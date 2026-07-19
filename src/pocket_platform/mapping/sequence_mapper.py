"""Sequence-aware mapping from refined literature residues to structure chains."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Protocol

from pydantic import BaseModel, Field

from pocket_platform.config import SequenceMappingSettings
from pocket_platform.mapping.alignment_utils import (
    PairwiseAlignmentResult,
    ResidueCorrespondence,
    align_sequences,
)
from pocket_platform.schemas.common import ResidueIdentity, WarningRecord
from pocket_platform.schemas.literature import ExtractedResidueMention
from pocket_platform.schemas.mapping import (
    CandidateResidueMapping,
    MappingResult,
    ResolvedResidueMapping,
    SequenceAlignmentSummary,
)
from pocket_platform.schemas.structure import (
    ChainSequence,
    ProteinStructureSummary,
    StructureResidue,
)
from pocket_platform.structure.parser import StructureParseResult
from pocket_platform.structure.residue_utils import one_letter_code


class StructureLike(Protocol):
    """Protocol for parser outputs that expose a structure summary."""

    summary: ProteinStructureSummary


class ChainMappingAudit(BaseModel):
    """Chain-level sequence mapping audit record."""

    chain_id: str
    accepted: bool
    reason: str
    sequence_identity: float = Field(ge=0.0, le=1.0)
    query_coverage: float = Field(ge=0.0, le=1.0)
    chain_coverage: float = Field(ge=0.0, le=1.0)
    alignment_score: float


class ResidueMappingAttempt(BaseModel):
    """Audit record for a literature residue mapping attempt."""

    mention_id: str
    source_notation: str
    chain_id: str | None = None
    status: str
    reason: str
    mapped_residue: ResidueIdentity | None = None


class SequenceMappingResult(BaseModel):
    """Complete deterministic sequence-mapping output plus audit details."""

    mapping_result: MappingResult
    chain_audits: list[ChainMappingAudit] = Field(default_factory=list)
    correspondence_table: list[ResidueCorrespondence] = Field(default_factory=list)
    residue_attempts: list[ResidueMappingAttempt] = Field(default_factory=list)
    unmatched_mentions: list[ExtractedResidueMention] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)


class SequenceMapper:
    """Map literature residue mentions to every compatible protein chain."""

    def __init__(self, settings: SequenceMappingSettings) -> None:
        self.settings = settings

    def map_residues(
        self,
        *,
        requested_target: str,
        refined_mentions: list[ExtractedResidueMention],
        structure: ProteinStructureSummary | StructureParseResult | StructureLike,
        target_sequence: str | None = None,
        target_sequence_id: str | None = None,
    ) -> SequenceMappingResult:
        """Map refined literature residue mentions to compatible structure chains."""

        summary = _summary_from_structure(structure)
        resolved_target_id = target_sequence_id or requested_target
        residues_by_chain = _residues_by_chain(summary.residues)
        if target_sequence:
            return self._map_with_sequence(
                target_sequence=target_sequence,
                target_sequence_id=resolved_target_id,
                mentions=refined_mentions,
                chains=summary.chains,
                residues_by_chain=residues_by_chain,
            )
        return self._map_by_direct_numbering(
            target_sequence_id=resolved_target_id,
            mentions=refined_mentions,
            chains=summary.chains,
            residues_by_chain=residues_by_chain,
        )

    def _map_with_sequence(
        self,
        *,
        target_sequence: str,
        target_sequence_id: str,
        mentions: list[ExtractedResidueMention],
        chains: list[ChainSequence],
        residues_by_chain: dict[str, list[StructureResidue]],
    ) -> SequenceMappingResult:
        alignments: list[SequenceAlignmentSummary] = []
        chain_audits: list[ChainMappingAudit] = []
        accepted_chains: dict[str, PairwiseAlignmentResult] = {}
        correspondence_table: list[ResidueCorrespondence] = []

        for chain in chains:
            alignment_result = align_sequences(target_sequence, chain.sequence)
            accepted, reason = self._chain_acceptance(alignment_result)
            chain_audits.append(
                ChainMappingAudit(
                    chain_id=chain.chain_id,
                    accepted=accepted,
                    reason=reason,
                    sequence_identity=alignment_result.sequence_identity,
                    query_coverage=alignment_result.query_coverage,
                    chain_coverage=alignment_result.chain_coverage,
                    alignment_score=alignment_result.alignment_score,
                )
            )
            summary = _alignment_summary(target_sequence_id, chain.chain_id, alignment_result)
            alignments.append(summary)
            if accepted:
                accepted_chains[chain.chain_id] = alignment_result
                correspondence_table.extend(alignment_result.correspondences)

        residue_mappings: list[ResolvedResidueMapping] = []
        residue_attempts: list[ResidueMappingAttempt] = []
        unmatched_mentions: list[ExtractedResidueMention] = []
        for mention in mentions:
            candidates: list[CandidateResidueMapping] = []
            chain_ids = _candidate_chain_ids(mention, accepted_chains.keys())
            if not chain_ids:
                residue_attempts.append(
                    _attempt(
                        mention,
                        None,
                        "unmatched",
                        "explicit literature chain is not sequence-compatible",
                    )
                )
            for chain_id in chain_ids:
                candidate, attempt = self._candidate_from_alignment(
                    mention=mention,
                    chain_id=chain_id,
                    alignment_result=accepted_chains[chain_id],
                    alignment_summary=_alignment_summary(
                        target_sequence_id,
                        chain_id,
                        accepted_chains[chain_id],
                    ),
                    chain_residues=residues_by_chain.get(chain_id, []),
                )
                residue_attempts.append(attempt)
                if candidate is not None:
                    candidates.append(candidate)
            if candidates:
                residue_mappings.append(_resolved_mapping(mention, candidates))
            else:
                unmatched_mentions.append(mention)

        warnings = _warnings_for_mapping(unmatched_mentions)
        return SequenceMappingResult(
            mapping_result=MappingResult(
                alignments=alignments,
                residue_mappings=residue_mappings,
                warnings=warnings,
            ),
            chain_audits=chain_audits,
            correspondence_table=correspondence_table,
            residue_attempts=residue_attempts,
            unmatched_mentions=unmatched_mentions,
            warnings=warnings,
        )

    def _map_by_direct_numbering(
        self,
        *,
        target_sequence_id: str,
        mentions: list[ExtractedResidueMention],
        chains: list[ChainSequence],
        residues_by_chain: dict[str, list[StructureResidue]],
    ) -> SequenceMappingResult:
        warnings = [
            WarningRecord(
                code="target_sequence_absent",
                message="target sequence absent; used direct residue numbering fallback",
            )
        ]
        chain_ids = [chain.chain_id for chain in chains]
        pseudo_alignments = [
            SequenceAlignmentSummary(
                target_sequence_id=target_sequence_id,
                chain_id=chain_id,
                sequence_identity=0.0,
                coverage=0.0,
                gaps=0,
                method="direct_numbering_without_target_sequence",
            )
            for chain_id in chain_ids
        ]

        residue_mappings: list[ResolvedResidueMapping] = []
        residue_attempts: list[ResidueMappingAttempt] = []
        unmatched_mentions: list[ExtractedResidueMention] = []
        for mention in mentions:
            candidates: list[CandidateResidueMapping] = []
            for chain_id in _candidate_chain_ids(mention, chain_ids):
                candidate, attempt = _candidate_from_direct_numbering(
                    mention=mention,
                    chain_id=chain_id,
                    chain_residues=residues_by_chain.get(chain_id, []),
                    alignment_summary=next(
                        item for item in pseudo_alignments if item.chain_id == chain_id
                    ),
                )
                residue_attempts.append(attempt)
                if candidate is not None:
                    candidates.append(candidate)
            if candidates:
                residue_mappings.append(_resolved_mapping(mention, candidates))
            else:
                unmatched_mentions.append(mention)
        warnings.extend(_warnings_for_mapping(unmatched_mentions))
        return SequenceMappingResult(
            mapping_result=MappingResult(
                alignments=pseudo_alignments,
                residue_mappings=residue_mappings,
                warnings=warnings,
            ),
            chain_audits=[
                ChainMappingAudit(
                    chain_id=chain_id,
                    accepted=True,
                    reason="direct_numbering_fallback",
                    sequence_identity=0.0,
                    query_coverage=0.0,
                    chain_coverage=0.0,
                    alignment_score=0.0,
                )
                for chain_id in chain_ids
            ],
            residue_attempts=residue_attempts,
            unmatched_mentions=unmatched_mentions,
            warnings=warnings,
        )

    def _chain_acceptance(self, alignment_result: PairwiseAlignmentResult) -> tuple[bool, str]:
        if alignment_result.sequence_identity < self.settings.minimum_sequence_identity:
            return False, "sequence_identity_below_threshold"
        if alignment_result.conservative_coverage < self.settings.minimum_sequence_coverage:
            return False, "coverage_below_threshold"
        return True, "accepted_sequence_correspondence"

    def _candidate_from_alignment(
        self,
        *,
        mention: ExtractedResidueMention,
        chain_id: str,
        alignment_result: PairwiseAlignmentResult,
        alignment_summary: SequenceAlignmentSummary,
        chain_residues: list[StructureResidue],
    ) -> tuple[CandidateResidueMapping | None, ResidueMappingAttempt]:
        correspondence = next(
            (
                item
                for item in alignment_result.correspondences
                if item.query_position == mention.residue.residue_number
            ),
            None,
        )
        if correspondence is None:
            return None, _attempt(
                mention,
                chain_id,
                "unmatched",
                "literature residue aligns to a deletion or outside the target sequence",
            )
        structure_residue = _residue_by_sequence_position(
            chain_residues,
            correspondence.chain_sequence_position,
        )
        if structure_residue is None:
            return None, _attempt(
                mention,
                chain_id,
                "unmatched",
                "aligned chain residue is absent from parsed structure residues",
            )
        expected_code = one_letter_code(mention.residue.residue_name)
        observed_code = one_letter_code(structure_residue.identity.residue_name)
        method = "sequence_alignment_exact_residue"
        reason = "accepted_sequence_correspondence"
        confidence = min(alignment_summary.sequence_identity, alignment_summary.coverage)
        if expected_code != observed_code:
            method = "sequence_alignment_substituted_residue"
            reason = "substituted_or_residue_name_mismatch"
            confidence = min(confidence, 0.75)
        candidate = CandidateResidueMapping(
            source_mention=mention,
            mapped_residue=structure_residue.identity,
            alignment=alignment_summary,
            confidence=confidence,
            method=method,
        )
        return candidate, _attempt(
            mention,
            chain_id,
            "accepted" if expected_code == observed_code else "substituted",
            reason,
            structure_residue.identity,
        )


def _summary_from_structure(
    structure: ProteinStructureSummary | StructureParseResult | StructureLike,
) -> ProteinStructureSummary:
    if isinstance(structure, ProteinStructureSummary):
        return structure
    return structure.summary


def _residues_by_chain(residues: list[StructureResidue]) -> dict[str, list[StructureResidue]]:
    grouped: dict[str, list[StructureResidue]] = defaultdict(list)
    for residue in residues:
        grouped[residue.identity.chain_id or ""].append(residue)
    for chain_residues in grouped.values():
        chain_residues.sort(
            key=lambda item: (
                item.identity.residue_number,
                item.identity.insertion_code or "",
            )
        )
    return dict(grouped)


def _alignment_summary(
    target_sequence_id: str,
    chain_id: str,
    result: PairwiseAlignmentResult,
) -> SequenceAlignmentSummary:
    return SequenceAlignmentSummary(
        target_sequence_id=target_sequence_id,
        chain_id=chain_id,
        sequence_identity=result.sequence_identity,
        coverage=result.conservative_coverage,
        gaps=result.gaps,
        method=result.method,
    )


def _candidate_chain_ids(
    mention: ExtractedResidueMention,
    chain_ids: Iterable[str],
) -> list[str]:
    available = list(chain_ids)
    if mention.residue.chain_id is None:
        return available
    return [chain_id for chain_id in available if chain_id == mention.residue.chain_id]


def _residue_by_sequence_position(
    chain_residues: list[StructureResidue],
    sequence_position: int,
) -> StructureResidue | None:
    index = sequence_position - 1
    if index < 0 or index >= len(chain_residues):
        return None
    return chain_residues[index]


def _candidate_from_direct_numbering(
    *,
    mention: ExtractedResidueMention,
    chain_id: str,
    chain_residues: list[StructureResidue],
    alignment_summary: SequenceAlignmentSummary,
) -> tuple[CandidateResidueMapping | None, ResidueMappingAttempt]:
    structure_residue = next(
        (
            residue
            for residue in chain_residues
            if residue.identity.residue_number == mention.residue.residue_number
            and residue.identity.insertion_code == mention.residue.insertion_code
        ),
        None,
    )
    if structure_residue is None:
        return None, _attempt(
            mention,
            chain_id,
            "unmatched",
            "direct residue number not present in chain",
        )
    expected_code = one_letter_code(mention.residue.residue_name)
    observed_code = one_letter_code(structure_residue.identity.residue_name)
    if expected_code != observed_code:
        return None, _attempt(
            mention,
            chain_id,
            "rejected",
            "direct residue number has residue-name mismatch",
            structure_residue.identity,
        )
    candidate = CandidateResidueMapping(
        source_mention=mention,
        mapped_residue=structure_residue.identity,
        alignment=alignment_summary,
        confidence=0.5,
        method="direct_numbering_without_target_sequence",
    )
    return candidate, _attempt(
        mention,
        chain_id,
        "accepted",
        "accepted_direct_numbering_fallback",
        structure_residue.identity,
    )


def _resolved_mapping(
    mention: ExtractedResidueMention,
    candidates: list[CandidateResidueMapping],
) -> ResolvedResidueMapping:
    if len(candidates) == 1:
        return ResolvedResidueMapping(
            source_mention=mention,
            candidates=candidates,
            selected_candidate=candidates[0],
        )
    return ResolvedResidueMapping(
        source_mention=mention,
        candidates=candidates,
        is_ambiguous=True,
        ambiguity_reason="multiple compatible chain mappings",
    )


def _attempt(
    mention: ExtractedResidueMention,
    chain_id: str | None,
    status: str,
    reason: str,
    mapped_residue: ResidueIdentity | None = None,
) -> ResidueMappingAttempt:
    return ResidueMappingAttempt(
        mention_id=mention.mention_id,
        source_notation=mention.source_notation,
        chain_id=chain_id,
        status=status,
        reason=reason,
        mapped_residue=mapped_residue,
    )


def _warnings_for_mapping(unmatched_mentions: list[ExtractedResidueMention]) -> list[WarningRecord]:
    return [
        WarningRecord(
            code="unmatched_residue",
            message=f"literature residue could not be mapped: {mention.source_notation}",
            related_id=mention.mention_id,
        )
        for mention in unmatched_mentions
    ]
