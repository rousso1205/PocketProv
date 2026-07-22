"""Adapters from normalized evidence JSON to Stage 9b raw match evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pocket_platform.evaluation.benchmark_models import (
    NORMALIZED_EVIDENCE_SCHEMA_VERSION,
    NormalizedEvidenceDocument,
)
from pocket_platform.evaluation.models import RawMatchEvidence


class EvidenceAdapterError(ValueError):
    """Base class for Stage 9c evidence-adapter failures."""


class UnsupportedEvidenceFormatError(EvidenceAdapterError):
    """Raised when an evidence document has an unsupported shape or version."""


class EvidenceAdaptationError(EvidenceAdapterError):
    """Raised when normalized evidence cannot become RawMatchEvidence."""


def load_normalized_evidence(path: Path) -> NormalizedEvidenceDocument:
    """Load a normalized Stage 9c evidence document without guessing formats."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise EvidenceAdaptationError(f"could not read evidence file: {error}") from error
    except json.JSONDecodeError as error:
        raise EvidenceAdaptationError(f"evidence file is not valid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise UnsupportedEvidenceFormatError("evidence document must be a JSON object")
    schema_version = payload.get("schema_version")
    if schema_version != NORMALIZED_EVIDENCE_SCHEMA_VERSION:
        raise UnsupportedEvidenceFormatError(
            f"unsupported evidence schema_version: {schema_version!r}"
        )
    try:
        return NormalizedEvidenceDocument.model_validate(payload)
    except ValidationError as error:
        raise EvidenceAdaptationError(f"normalized evidence validation failed: {error}") from error


def adapt_normalized_candidate(candidate_payload: dict[str, Any]) -> RawMatchEvidence:
    """Adapt one normalized candidate object to RawMatchEvidence."""

    try:
        return RawMatchEvidence.model_validate(candidate_payload)
    except ValidationError as error:
        raise EvidenceAdaptationError(f"candidate evidence validation failed: {error}") from error


def adapt_target_evidence(document: NormalizedEvidenceDocument) -> list[RawMatchEvidence]:
    """Adapt all candidates in deterministic candidate-ID order."""

    adapted = [adapt_normalized_candidate(candidate) for candidate in document.candidates]
    return sorted(adapted, key=lambda item: item.candidate_id)
