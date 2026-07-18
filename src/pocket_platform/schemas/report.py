"""Schemas for analysis jobs, validation results, and auditable reports."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from pocket_platform.schemas.common import EvidenceSpan, FileArtifact, WarningRecord
from pocket_platform.schemas.fpocket import FpocketRunResult
from pocket_platform.schemas.grid import GridGenerationResult
from pocket_platform.schemas.literature import LiteratureRefinementResult, PaperRelevance
from pocket_platform.schemas.mapping import MappingResult
from pocket_platform.schemas.matching import MergeDecision, MergedPocket, PocketMatchResult
from pocket_platform.schemas.structure import ProteinStructureSummary


class AnalysisJob(BaseModel):
    """User-requested local analysis job."""

    job_id: str
    target_name: str
    gene_symbol: str | None = None
    uniprot_id: str | None = None
    structure_file: FileArtifact
    paper_files: list[FileArtifact] = Field(min_length=1)
    artifact_manifest: list[FileArtifact] = Field(default_factory=list)
    created_at: datetime


class ValidationResult(BaseModel):
    """Retrospective ligand validation kept separate from production ranking."""

    validation_id: str
    validation_type: str = "retrospective_ligand_validation"
    ligand_id: str | None = None
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    result: str
    used_for_production_ranking: bool = False


class ReportSummary(BaseModel):
    """Explicit report counts supplied by reporting code and validated by schemas."""

    extracted_residue_count: int = Field(ge=0)
    retained_target_residue_count: int = Field(ge=0)
    rejected_residue_count: int = Field(ge=0)
    mapped_residue_count: int = Field(ge=0)
    ambiguous_residue_count: int = Field(ge=0)
    unmatched_residue_count: int = Field(ge=0)
    fpocket_candidate_count: int = Field(ge=0)
    merged_pocket_count: int = Field(ge=0)
    selected_pocket_count: int = Field(ge=0)
    generated_file_count: int = Field(ge=0)


class CompletePocketReport(BaseModel):
    """Complete auditable report for one analysis job."""

    job: AnalysisJob
    summary: ReportSummary
    structure: ProteinStructureSummary
    paper_relevance: list[PaperRelevance]
    literature_refinement: list[LiteratureRefinementResult]
    mapping_result: MappingResult
    fpocket_result: FpocketRunResult
    pocket_matches: list[PocketMatchResult] = Field(default_factory=list)
    merge_decisions: list[MergeDecision] = Field(default_factory=list)
    merged_pockets: list[MergedPocket] = Field(default_factory=list)
    grid_results: list[GridGenerationResult] = Field(default_factory=list)
    validation_results: list[ValidationResult] = Field(default_factory=list)
    source_artifacts: list[FileArtifact] = Field(default_factory=list)
    generated_files: list[FileArtifact] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def summary_counts_must_match_available_nested_data(self) -> CompletePocketReport:
        """Validate supplied summary counts without recalculating or overwriting them."""

        accepted = sum(len(result.accepted_mentions) for result in self.literature_refinement)
        rejected = sum(len(result.rejected_mentions) for result in self.literature_refinement)
        extracted = accepted + rejected
        ambiguous = sum(1 for item in self.mapping_result.residue_mappings if item.is_ambiguous)
        mapped = sum(
            1
            for item in self.mapping_result.residue_mappings
            if not item.is_ambiguous and item.selected_candidate is not None
        )
        expected_counts = {
            "extracted_residue_count": extracted,
            "retained_target_residue_count": accepted,
            "rejected_residue_count": rejected,
            "mapped_residue_count": mapped,
            "ambiguous_residue_count": ambiguous,
            "fpocket_candidate_count": len(self.fpocket_result.candidates),
            "merged_pocket_count": len(self.merged_pockets),
            "selected_pocket_count": len(self.grid_results),
            "generated_file_count": len(self.generated_files),
        }
        for field_name, expected in expected_counts.items():
            supplied = getattr(self.summary, field_name)
            if supplied != expected:
                msg = f"{field_name}={supplied} does not match nested report count {expected}"
                raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def source_artifact_ids_must_resolve_to_manifest(self) -> CompletePocketReport:
        """Ensure source_artifact_id references resolve against job/report manifests."""

        artifacts = [
            self.job.structure_file,
            *self.job.paper_files,
            *self.job.artifact_manifest,
            *self.source_artifacts,
            *self.generated_files,
        ]
        artifact_ids = {artifact.artifact_id for artifact in artifacts if artifact.artifact_id}
        source_ids = {self.structure.metadata.source_artifact_id}
        missing = sorted(source_id for source_id in source_ids if source_id not in artifact_ids)
        if missing:
            msg = f"source_artifact_id values are not present in artifact manifest: {missing}"
            raise ValueError(msg)
        return self
