"""Normalize raw Fpocket descriptors for ranking without changing parser output."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from pocket_platform.schemas.fpocket import FpocketCandidate

DescriptorName = Literal[
    "score",
    "druggability_score",
    "volume",
    "alpha_sphere_count",
    "mean_alpha_sphere_radius",
]

BOUNDED_DESCRIPTOR_RANGES: dict[DescriptorName, tuple[float, float]] = {
    "druggability_score": (0.0, 1.0),
}
UNBOUNDED_DESCRIPTORS: tuple[DescriptorName, ...] = (
    "score",
    "volume",
    "alpha_sphere_count",
    "mean_alpha_sphere_radius",
)
ALL_DESCRIPTORS: tuple[DescriptorName, ...] = (
    "score",
    "druggability_score",
    "volume",
    "alpha_sphere_count",
    "mean_alpha_sphere_radius",
)


class NormalizedDescriptorRecord(BaseModel):
    """One raw descriptor and its ranking-normalized value."""

    candidate_id: str
    descriptor_name: DescriptorName
    raw_value: float | None = None
    normalized_value: float | None = Field(default=None, ge=0.0, le=1.0)
    normalization_method: str
    candidate_set_minimum: float | None = None
    candidate_set_maximum: float | None = None
    exclusion_reason: str | None = None
    provenance: str

    @model_validator(mode="after")
    def validate_record(self) -> NormalizedDescriptorRecord:
        """Ensure missing and present normalized descriptors are explicit."""

        if self.raw_value is not None and (
            math.isnan(self.raw_value) or math.isinf(self.raw_value)
        ):
            msg = f"{self.descriptor_name} raw value must be finite"
            raise ValueError(msg)
        if self.normalized_value is None and not self.exclusion_reason:
            msg = "unavailable normalized descriptors require exclusion_reason"
            raise ValueError(msg)
        if self.normalized_value is not None and self.raw_value is None:
            msg = "normalized descriptors require an auditable raw_value"
            raise ValueError(msg)
        return self


class DescriptorNormalizationResult(BaseModel):
    """Per-analysis-job descriptor normalization audit."""

    records: list[NormalizedDescriptorRecord] = Field(default_factory=list)

    def normalized_value(self, candidate_id: str, descriptor_name: DescriptorName) -> float | None:
        """Return one normalized descriptor value when available."""

        for record in self.records:
            if record.candidate_id == candidate_id and record.descriptor_name == descriptor_name:
                return record.normalized_value
        return None

    def candidate_has_missing_descriptors(self, candidate_id: str) -> bool:
        """Return whether any descriptor for a candidate was unavailable."""

        return any(
            record.candidate_id == candidate_id and record.normalized_value is None
            for record in self.records
        )


def normalize_fpocket_descriptors(
    candidates: list[FpocketCandidate],
) -> DescriptorNormalizationResult:
    """Normalize parsed Fpocket descriptors across one analysis-job candidate set."""

    ordered_candidates = sorted(candidates, key=lambda candidate: candidate.candidate_id)
    unbounded_parameters = {
        descriptor_name: _candidate_set_parameters(ordered_candidates, descriptor_name)
        for descriptor_name in UNBOUNDED_DESCRIPTORS
    }
    records: list[NormalizedDescriptorRecord] = []
    for candidate in ordered_candidates:
        for descriptor_name in ALL_DESCRIPTORS:
            raw_value = _descriptor_value(candidate, descriptor_name)
            provenance = (
                candidate.descriptors.descriptor_source_artifact_id
                or candidate.candidate_id
            )
            if descriptor_name in BOUNDED_DESCRIPTOR_RANGES:
                records.append(
                    _bounded_record(
                        candidate_id=candidate.candidate_id,
                        descriptor_name=descriptor_name,
                        raw_value=raw_value,
                        provenance=provenance,
                    )
                )
            else:
                minimum, maximum = unbounded_parameters[descriptor_name]
                records.append(
                    _unbounded_record(
                        candidate_id=candidate.candidate_id,
                        descriptor_name=descriptor_name,
                        raw_value=raw_value,
                        minimum=minimum,
                        maximum=maximum,
                        provenance=provenance,
                    )
                )
    return DescriptorNormalizationResult(records=records)


def _bounded_record(
    *,
    candidate_id: str,
    descriptor_name: DescriptorName,
    raw_value: float | None,
    provenance: str,
) -> NormalizedDescriptorRecord:
    if raw_value is None:
        return NormalizedDescriptorRecord(
            candidate_id=candidate_id,
            descriptor_name=descriptor_name,
            normalization_method="bounded_0_1",
            exclusion_reason="missing",
            provenance=provenance,
        )
    _validate_finite(raw_value, descriptor_name)
    lower, upper = BOUNDED_DESCRIPTOR_RANGES[descriptor_name]
    if raw_value < lower or raw_value > upper:
        msg = f"{descriptor_name} must be within documented range {lower}..{upper}"
        raise ValueError(msg)
    return NormalizedDescriptorRecord(
        candidate_id=candidate_id,
        descriptor_name=descriptor_name,
        raw_value=raw_value,
        normalized_value=raw_value,
        normalization_method="bounded_0_1",
        provenance=provenance,
    )


def _unbounded_record(
    *,
    candidate_id: str,
    descriptor_name: DescriptorName,
    raw_value: float | None,
    minimum: float | None,
    maximum: float | None,
    provenance: str,
) -> NormalizedDescriptorRecord:
    if raw_value is None:
        return NormalizedDescriptorRecord(
            candidate_id=candidate_id,
            descriptor_name=descriptor_name,
            normalization_method="candidate_set_min_max",
            candidate_set_minimum=minimum,
            candidate_set_maximum=maximum,
            exclusion_reason="missing",
            provenance=provenance,
        )
    _validate_finite(raw_value, descriptor_name)
    if minimum is None or maximum is None:
        return NormalizedDescriptorRecord(
            candidate_id=candidate_id,
            descriptor_name=descriptor_name,
            raw_value=raw_value,
            normalization_method="candidate_set_min_max",
            exclusion_reason="no_candidate_set_parameters",
            provenance=provenance,
        )
    if minimum == maximum:
        return NormalizedDescriptorRecord(
            candidate_id=candidate_id,
            descriptor_name=descriptor_name,
            raw_value=raw_value,
            normalized_value=0.5,
            normalization_method="candidate_set_min_max_identical_values_neutral_0_5",
            candidate_set_minimum=minimum,
            candidate_set_maximum=maximum,
            provenance=provenance,
        )
    return NormalizedDescriptorRecord(
        candidate_id=candidate_id,
        descriptor_name=descriptor_name,
        raw_value=raw_value,
        normalized_value=(raw_value - minimum) / (maximum - minimum),
        normalization_method="candidate_set_min_max",
        candidate_set_minimum=minimum,
        candidate_set_maximum=maximum,
        provenance=provenance,
    )


def _candidate_set_parameters(
    candidates: list[FpocketCandidate],
    descriptor_name: DescriptorName,
) -> tuple[float | None, float | None]:
    values = []
    for candidate in candidates:
        value = _descriptor_value(candidate, descriptor_name)
        if value is None:
            continue
        _validate_finite(value, descriptor_name)
        values.append(value)
    if not values:
        return None, None
    return min(values), max(values)


def _descriptor_value(candidate: FpocketCandidate, descriptor_name: DescriptorName) -> float | None:
    value = getattr(candidate.descriptors, descriptor_name)
    return float(value) if value is not None else None


def _validate_finite(value: float, descriptor_name: DescriptorName) -> None:
    if math.isnan(value) or math.isinf(value):
        msg = f"{descriptor_name} must be finite"
        raise ValueError(msg)
