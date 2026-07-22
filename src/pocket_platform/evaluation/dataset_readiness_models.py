"""Models for Stage 9e real benchmark dataset readiness checks."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator


class TargetReadinessStatus(StrEnum):
    """Per-target Stage 9e readiness status."""

    READY = "ready"
    PARTIALLY_READY = "partially_ready"
    MISSING_STRUCTURE = "missing_structure"
    MISSING_FULL_TEXT = "missing_full_text"
    MISSING_STAGE8_OUTPUT = "missing_stage8_output"
    UNSUPPORTED_STAGE8_ARTIFACT = "unsupported_stage8_artifact"
    TARGET_SPECIFIC_STAGE8_COUPLING = "target_specific_stage8_coupling"
    ANOTHER_EXPLICIT_STATUS = "another_explicit_status"


class OverallReadinessStatus(StrEnum):
    """Aggregate Stage 9e dataset readiness status."""

    ALL_TARGETS_READY = "all_targets_ready"
    PARTIALLY_READY = "partially_ready"
    BLOCKED = "blocked"


class FullTextStatus(StrEnum):
    """Conservative declaration of article full-text availability."""

    DECLARED_FULL_TEXT = "declared_full_text"
    UNKNOWN = "unknown"
    MISSING = "missing"


class Stage8CouplingStatus(StrEnum):
    """Read-only classification of the current Stage 8 validation entry point."""

    TARGET_INDEPENDENT = "target_independent"
    GSK3B_SPECIFIC = "gsk3b_specific"
    PARTIALLY_GENERIC_WITH_TARGET_CONSTANTS = "partially_generic_with_target_constants"


class DatasetTargetDefinition(BaseModel):
    """One target record in the Stage 9e preparation manifest."""

    target_id: str = Field(min_length=1)
    target_name: str = Field(min_length=1)
    gene_symbol: str | None = None
    target_class: str = Field(min_length=1)
    pdb_id: str | None = None
    structure_path: Path
    article_path: Path
    article_metadata_path: Path
    stage8_output_path: Path
    retrospective_validation_path: Path | None = None
    expected_site_type: str | None = None
    dataset_status: TargetReadinessStatus = TargetReadinessStatus.PARTIALLY_READY
    enabled: bool = True
    notes: str | None = None

    @model_validator(mode="after")
    def paths_must_be_relative(self) -> DatasetTargetDefinition:
        """Require serialized paths to remain relative and non-injective."""

        for field_name in (
            "structure_path",
            "article_path",
            "article_metadata_path",
            "stage8_output_path",
            "retrospective_validation_path",
        ):
            value = getattr(self, field_name)
            if value is None:
                continue
            _validate_relative_path(field_name, value)
        return self


class DatasetPreparationManifest(BaseModel):
    """Stage 9e real benchmark preparation manifest.

    This is a preparation manifest. It can generate a Stage 9d manifest later
    after targets have ready frozen Stage 8 outputs.
    """

    benchmark_id: str = Field(min_length=1)
    targets: list[DatasetTargetDefinition] = Field(min_length=1)
    output_root: Path = Path("results")
    strict_target_mode: bool = False
    continue_on_target_failure: bool = True
    require_retrospective_validation: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def paths_must_be_relative(self) -> DatasetPreparationManifest:
        """Keep manifest output paths relative for portability."""

        _validate_relative_path("output_root", self.output_root)
        return self


class Stage8CouplingReview(BaseModel):
    """Read-only Stage 8 target-coupling review."""

    status: Stage8CouplingStatus
    inspected_file: str
    target_specific_constants: list[str] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)


class TargetReadinessResult(BaseModel):
    """Readiness result for one Stage 9e target."""

    target_id: str
    target_name: str
    target_class: str
    pdb_id: str | None = None
    status: TargetReadinessStatus
    structure_available: bool
    article_available: bool
    full_text_status: FullTextStatus
    stage8_output_available: bool
    stage8_metrics_available: bool
    pipeline_state_available: bool
    metadata_available: bool
    provenance_available: bool
    validation_placeholder_available: bool
    no_absolute_serialized_paths: bool
    no_expected_residues_in_manifest: bool
    no_ligand_data_in_production_manifest: bool
    missing_inputs: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    notes: str | None = None


class DatasetReadinessReport(BaseModel):
    """Complete Stage 9e dataset readiness report."""

    benchmark_id: str
    overall_status: OverallReadinessStatus
    target_count: int
    ready_target_count: int
    partially_ready_target_count: int
    blocked_target_count: int
    targets: list[TargetReadinessResult]
    stage8_coupling: Stage8CouplingReview
    missing_inputs: list[str] = Field(default_factory=list)
    gsk3b_frozen_artifact_status: str
    prerequisites_for_stage9f: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _validate_relative_path(field_name: str, path: Path) -> None:
    if path.is_absolute():
        msg = f"{field_name} must be relative"
        raise ValueError(msg)
    if ".." in path.parts:
        msg = f"{field_name} must not contain parent traversal"
        raise ValueError(msg)
