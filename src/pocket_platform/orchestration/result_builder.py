"""Build locked reports from completed orchestration state."""

from __future__ import annotations

from datetime import UTC, datetime

from pocket_platform.fpocket.runner import FpocketExecutionResult
from pocket_platform.jobs.artifacts import load_manifest
from pocket_platform.jobs.manager import JobWorkspace
from pocket_platform.mapping.sequence_mapper import SequenceMappingResult
from pocket_platform.schemas.common import FileArtifact, WarningRecord
from pocket_platform.schemas.fpocket import FpocketRunResult
from pocket_platform.schemas.grid import GridGenerationResult
from pocket_platform.schemas.literature import LiteratureRefinementResult, PaperRelevance
from pocket_platform.schemas.mapping import MappingResult
from pocket_platform.schemas.matching import MergeDecision, MergedPocket, PocketMatchResult
from pocket_platform.schemas.report import AnalysisJob, CompletePocketReport, ReportSummary
from pocket_platform.schemas.structure import ProteinStructureSummary


def build_complete_report(
    *,
    job_id: str,
    target_name: str,
    gene_symbol: str | None,
    uniprot_id: str | None,
    structure_file: FileArtifact,
    paper_files: list[FileArtifact],
    workspace: JobWorkspace,
    structure: ProteinStructureSummary,
    paper_relevance: list[PaperRelevance],
    literature_refinement: list[LiteratureRefinementResult],
    sequence_mapping: SequenceMappingResult,
    fpocket_execution: FpocketExecutionResult,
    pocket_matches: list[PocketMatchResult],
    merge_decisions: list[MergeDecision],
    merged_pockets: list[MergedPocket],
    grid_results: list[GridGenerationResult],
    generated_files: list[FileArtifact],
    warnings: list[WarningRecord],
) -> CompletePocketReport:
    """Build a schema-validated complete report without recalculating silently."""

    manifest = load_manifest(workspace.job_directory)
    mapping_result = sequence_mapping.mapping_result
    report = CompletePocketReport(
        job=AnalysisJob(
            job_id=job_id,
            target_name=target_name,
            gene_symbol=gene_symbol,
            uniprot_id=uniprot_id,
            structure_file=structure_file,
            paper_files=paper_files,
            artifact_manifest=manifest,
            created_at=datetime.now(UTC),
        ),
        summary=_summary(
            literature_refinement=literature_refinement,
            mapping_result=mapping_result,
            sequence_mapping=sequence_mapping,
            fpocket_result=fpocket_execution.run_result,
            merged_pockets=merged_pockets,
            grid_results=grid_results,
            generated_files=generated_files,
        ),
        structure=structure,
        paper_relevance=paper_relevance,
        literature_refinement=literature_refinement,
        mapping_result=mapping_result,
        fpocket_result=fpocket_execution.run_result,
        pocket_matches=pocket_matches,
        merge_decisions=merge_decisions,
        merged_pockets=merged_pockets,
        grid_results=grid_results,
        source_artifacts=[structure_file, *paper_files],
        generated_files=generated_files,
        warnings=warnings,
    )
    return report


def _summary(
    *,
    literature_refinement: list[LiteratureRefinementResult],
    mapping_result: MappingResult,
    sequence_mapping: SequenceMappingResult,
    fpocket_result: FpocketRunResult,
    merged_pockets: list[MergedPocket],
    grid_results: list[GridGenerationResult],
    generated_files: list[FileArtifact],
) -> ReportSummary:
    accepted = sum(len(result.accepted_mentions) for result in literature_refinement)
    rejected = sum(len(result.rejected_mentions) for result in literature_refinement)
    ambiguous = sum(1 for item in mapping_result.residue_mappings if item.is_ambiguous)
    mapped = sum(
        1
        for item in mapping_result.residue_mappings
        if not item.is_ambiguous and item.selected_candidate is not None
    )
    return ReportSummary(
        extracted_residue_count=accepted + rejected,
        retained_target_residue_count=accepted,
        rejected_residue_count=rejected,
        mapped_residue_count=mapped,
        ambiguous_residue_count=ambiguous,
        unmatched_residue_count=len(sequence_mapping.unmatched_mentions),
        fpocket_candidate_count=len(fpocket_result.candidates),
        merged_pocket_count=len(merged_pockets),
        selected_pocket_count=len(grid_results),
        generated_file_count=len(generated_files),
    )
