"""Models for Stage 17 Alzheimer's eight-target benchmark readiness."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

ALZHEIMERS_STAGE17_MILESTONE = "Stage 17 — Alzheimer’s Eight-Target Benchmark Framework"
ALZHEIMERS8_TARGET_IDS: tuple[str, ...] = (
    "bace1",
    "gsk3b",
    "ache",
    "bche",
    "maob",
    "hdac2",
    "sigmar1",
    "chrm1",
)


class InputStatus(StrEnum):
    """Readiness status for target input categories."""

    MISSING = "missing"
    PLACEHOLDER = "placeholder"
    AVAILABLE = "available"
    VALIDATED = "validated"


class Stage8Status(StrEnum):
    """Readiness status for frozen Stage 8 artifacts."""

    NOT_STARTED = "not_started"
    UNAVAILABLE = "unavailable"
    AVAILABLE = "available"
    FROZEN = "frozen"
    FAILED = "failed"


class BenchmarkStatus(StrEnum):
    """Target-level benchmark preparation status."""

    PLACEHOLDER = "placeholder"
    INCOMPLETE = "incomplete"
    READY_FOR_STAGE8 = "ready_for_stage8"
    READY_FOR_STAGE9 = "ready_for_stage9"
    PUBLICATION_CANDIDATE = "publication_candidate"


class SourceProvenanceRecord(BaseModel):
    """Optional non-assertive provenance record for readiness metadata."""

    metadata_source: str | None = None
    structure_source: str | None = None
    literature_source: str | None = None
    date_recorded: str | None = None
    recorded_by: str | None = None
    verification_status: str | None = "placeholder"


class AlzheimerTargetMetadata(BaseModel):
    """Readiness metadata for one Stage 17 target.

    Fields are required in the JSON object, but most scientific identifiers may
    remain null until user-supplied files and verified metadata are available.
    """

    target_id: str = Field(min_length=1)
    target_name: str | None = None
    gene_symbol: str | None = None
    protein_class: str | None = None
    uniprot_id: str | None = None
    preferred_pdb: str | None = None
    preferred_chain: str | None = None
    preferred_ligand: str | None = None
    expected_validation_type: str | None = None
    structure_status: InputStatus
    literature_status: InputStatus
    stage8_status: Stage8Status
    benchmark_status: BenchmarkStatus
    notes: str | None = None
    source_provenance: list[SourceProvenanceRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def target_id_must_be_lowercase(self) -> AlzheimerTargetMetadata:
        """Keep target IDs deterministic and path-compatible."""

        if self.target_id != self.target_id.lower():
            msg = "target_id must be lowercase"
            raise ValueError(msg)
        return self


class AlzheimerBenchmarkManifest(BaseModel):
    """Manifest for the Stage 17 readiness-only benchmark dataset."""

    benchmark_name: str = Field(min_length=1)
    benchmark_version: str = Field(min_length=1)
    milestone: Literal["Stage 17 — Alzheimer’s Eight-Target Benchmark Framework"]
    benchmark_date: str = Field(min_length=1)
    target_count: int = Field(ge=1)
    target_ids: list[str] = Field(min_length=1)
    policy_set: list[str] = Field(min_length=1)
    data_scope: Literal["readiness_metadata_only"]
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def target_count_must_match_ids(self) -> AlzheimerBenchmarkManifest:
        """Ensure manifest counts and ordered target IDs remain consistent."""

        if self.target_count != len(self.target_ids):
            msg = "target_count must equal number of target_ids"
            raise ValueError(msg)
        if self.target_ids != sorted(self.target_ids):
            msg = "target_ids must be deterministically sorted"
            raise ValueError(msg)
        return self


class AlzheimerTargetReadiness(BaseModel):
    """Computed readiness flags for one Stage 17 target."""

    target_id: str
    metadata_complete: bool
    metadata_minimally_complete: bool
    structure_available: bool
    literature_available: bool
    frozen_stage8_output_available: bool
    placeholder_only: bool
    ready_for_stage8: bool
    ready_for_stage9: bool
    ready_for_publication: bool
    missing_requirements: list[str] = Field(default_factory=list)
    readiness_warnings: list[str] = Field(default_factory=list)


class AlzheimerReadinessSummary(BaseModel):
    """Aggregate counts for Stage 17 readiness."""

    complete_target_count: int = Field(ge=0)
    metadata_minimally_complete_count: int = Field(ge=0)
    structure_available_count: int = Field(ge=0)
    literature_available_count: int = Field(ge=0)
    frozen_stage8_available_count: int = Field(ge=0)
    ready_for_stage8_count: int = Field(ge=0)
    ready_for_stage9_count: int = Field(ge=0)
    ready_for_publication_count: int = Field(ge=0)


class AlzheimerBenchmarkReadinessReport(BaseModel):
    """Complete readiness-only report for the Alzheimer's eight-target benchmark."""

    benchmark_name: str
    milestone: str
    generated_at: str
    target_count: int
    readiness_summary: AlzheimerReadinessSummary
    per_target_readiness: list[AlzheimerTargetReadiness]
    missing_structures: list[str] = Field(default_factory=list)
    missing_literature: list[str] = Field(default_factory=list)
    incomplete_metadata: list[str] = Field(default_factory=list)
    missing_frozen_stage8_outputs: list[str] = Field(default_factory=list)
    placeholder_only_targets: list[str] = Field(default_factory=list)
    ready_for_stage8_targets: list[str] = Field(default_factory=list)
    ready_for_stage9_targets: list[str] = Field(default_factory=list)
    ready_for_publication_targets: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AlzheimerBenchmarkPaths(BaseModel):
    """Canonical Stage 17 benchmark output paths."""

    root: Path
    manifest: Path
    readiness_json: Path
    readiness_markdown: Path


def stage17_paths(root: Path) -> AlzheimerBenchmarkPaths:
    """Return canonical paths for the Stage 17 readiness dataset."""

    return AlzheimerBenchmarkPaths(
        root=root,
        manifest=root / "manifest.json",
        readiness_json=root / "benchmark_readiness.json",
        readiness_markdown=root / "benchmark_readiness.md",
    )


def jsonable_model(value: BaseModel) -> dict[str, Any]:
    """Return JSON-compatible Pydantic model content."""

    return value.model_dump(mode="json")
