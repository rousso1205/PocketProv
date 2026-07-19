"""Pairwise sequence alignment helpers for residue-to-chain mapping."""

from __future__ import annotations

import importlib
from typing import Any

from pydantic import BaseModel, Field


class ResidueCorrespondence(BaseModel):
    """One aligned query residue position and chain sequence position."""

    query_position: int = Field(ge=1)
    chain_sequence_position: int = Field(ge=1)
    query_residue: str
    chain_residue: str
    is_match: bool


class PairwiseAlignmentResult(BaseModel):
    """Audit metrics from a target-vs-chain PairwiseAligner alignment."""

    query_sequence: str
    chain_sequence: str
    sequence_identity: float = Field(ge=0.0, le=1.0)
    query_coverage: float = Field(ge=0.0, le=1.0)
    chain_coverage: float = Field(ge=0.0, le=1.0)
    conservative_coverage: float = Field(ge=0.0, le=1.0)
    alignment_score: float
    gaps: int = Field(ge=0)
    correspondences: list[ResidueCorrespondence] = Field(default_factory=list)
    method: str = "biopython_pairwise_aligner_global"


def align_sequences(query_sequence: str, chain_sequence: str) -> PairwiseAlignmentResult:
    """Align a target sequence to a chain sequence using Biopython PairwiseAligner."""

    normalized_query = normalize_sequence(query_sequence)
    normalized_chain = normalize_sequence(chain_sequence)
    if not normalized_query or not normalized_chain:
        return PairwiseAlignmentResult(
            query_sequence=normalized_query,
            chain_sequence=normalized_chain,
            sequence_identity=0.0,
            query_coverage=0.0,
            chain_coverage=0.0,
            conservative_coverage=0.0,
            alignment_score=0.0,
            gaps=len(normalized_query) + len(normalized_chain),
        )

    pairwise_aligner_class = importlib.import_module("Bio.Align").PairwiseAligner
    aligner = pairwise_aligner_class()
    aligner.mode = "global"
    aligner.match_score = 1.0
    aligner.mismatch_score = 0.0
    aligner.open_gap_score = -1.0
    aligner.extend_gap_score = -0.5
    alignment = aligner.align(normalized_query, normalized_chain)[0]

    correspondences = _correspondences_from_blocks(
        normalized_query,
        normalized_chain,
        alignment.aligned,
    )
    aligned_count = len(correspondences)
    match_count = sum(1 for item in correspondences if item.is_match)
    query_covered = len({item.query_position for item in correspondences})
    chain_covered = len({item.chain_sequence_position for item in correspondences})
    query_coverage = query_covered / len(normalized_query)
    chain_coverage = chain_covered / len(normalized_chain)

    return PairwiseAlignmentResult(
        query_sequence=normalized_query,
        chain_sequence=normalized_chain,
        sequence_identity=match_count / aligned_count if aligned_count else 0.0,
        query_coverage=query_coverage,
        chain_coverage=chain_coverage,
        conservative_coverage=min(query_coverage, chain_coverage),
        alignment_score=float(alignment.score),
        gaps=len(normalized_query) + len(normalized_chain) - (2 * aligned_count),
        correspondences=correspondences,
    )


def normalize_sequence(sequence: str) -> str:
    """Normalize a protein sequence for deterministic alignment."""

    return "".join(character.upper() for character in sequence if not character.isspace())


def _correspondences_from_blocks(
    query_sequence: str,
    chain_sequence: str,
    aligned_blocks: Any,
) -> list[ResidueCorrespondence]:
    correspondences: list[ResidueCorrespondence] = []
    query_blocks = aligned_blocks[0]
    chain_blocks = aligned_blocks[1]
    for query_block, chain_block in zip(query_blocks, chain_blocks, strict=True):
        query_start = int(query_block[0])
        query_end = int(query_block[1])
        chain_start = int(chain_block[0])
        chain_end = int(chain_block[1])
        block_length = min(query_end - query_start, chain_end - chain_start)
        for offset in range(block_length):
            query_index = query_start + offset
            chain_index = chain_start + offset
            query_residue = query_sequence[query_index]
            chain_residue = chain_sequence[chain_index]
            correspondences.append(
                ResidueCorrespondence(
                    query_position=query_index + 1,
                    chain_sequence_position=chain_index + 1,
                    query_residue=query_residue,
                    chain_residue=chain_residue,
                    is_match=query_residue == chain_residue,
                )
            )
    return correspondences
