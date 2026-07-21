"""Baseline end-to-end analysis pipeline orchestration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import ArtifactWriteError, PocketPlatformError
from pocket_platform.fpocket.docker_runner import build_fpocket_runner
from pocket_platform.fpocket.runner import FpocketExecutionResult
from pocket_platform.grid.exporter import export_grid_csv, export_grid_pdb, export_grid_xyz
from pocket_platform.grid.generator import GridGenerationAudit, generate_pocket_grid
from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
    sha256_bytes,
)
from pocket_platform.jobs.manager import JobManager, JobWorkspace
from pocket_platform.literature.extraction import LiteraturePocketExtractor
from pocket_platform.literature.grobid_client import GrobidClient, GrobidParseResult
from pocket_platform.literature.refinement import LiteratureRefinementStage
from pocket_platform.literature.relevance import PaperRelevanceClassifier
from pocket_platform.literature.residue_filter import ResidueFilterResult, filter_extracted_residues
from pocket_platform.literature.target_attribution import ClauseTargetAttributor
from pocket_platform.llm.base import LLMClient
from pocket_platform.mapping.sequence_mapper import SequenceMapper, SequenceMappingResult
from pocket_platform.mapping.spatial_clustering import SpatialClusterer, SpatialClusteringResult
from pocket_platform.matching.pocket_matcher import CandidatePocketMatchAudit, PocketMatcher
from pocket_platform.merging.merge_engine import MergeEngine, PocketMergingResult
from pocket_platform.orchestration.result_builder import build_complete_report
from pocket_platform.orchestration.stages import (
    StageExecutionError,
    StageRecord,
    record_skipped_stage,
    run_stage,
)
from pocket_platform.ranking.descriptor_normalization import (
    DescriptorNormalizationResult,
    normalize_fpocket_descriptors,
)
from pocket_platform.ranking.scorer import PocketRankingResult, RankedPocket, RankingScorer
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, WarningRecord
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate
from pocket_platform.schemas.grid import GridGenerationResult, SelectedPocketReference
from pocket_platform.schemas.literature import (
    LiteratureExtractionResult,
    LiteratureRefinementResult,
    PaperRelevance,
)
from pocket_platform.schemas.matching import MergeDecision, MergedPocket, PocketMatchResult
from pocket_platform.schemas.report import CompletePocketReport
from pocket_platform.structure.parser import StructureParser, StructureParseResult


class InputFilePayload(BaseModel):
    """File bytes supplied to a local analysis job."""

    filename: str
    content: bytes
    artifact_id: str | None = None


class AnalysisPipelineRequest(BaseModel):
    """Baseline pipeline request for one local analysis job."""

    target_name: str
    gene_symbol: str | None = None
    uniprot_id: str | None = None
    target_aliases: list[str] = Field(default_factory=list)
    structure_file: InputFilePayload
    paper_files: list[InputFilePayload] = Field(min_length=1)
    job_id: str | None = None
    target_sequence: str | None = None
    target_sequence_id: str | None = None


class RegisteredInputs(BaseModel):
    """Manifest-backed input artifacts after validation and registration."""

    workspace: JobWorkspace
    structure_artifact: FileArtifact
    paper_artifacts: list[FileArtifact]

    model_config = {"arbitrary_types_allowed": True}


class AnalysisPipelineState(BaseModel):
    """Partial or complete outputs accumulated across orchestration stages."""

    registered_inputs: RegisteredInputs | None = None
    grobid_results: list[GrobidParseResult] = Field(default_factory=list)
    relevance_results: list[PaperRelevance] = Field(default_factory=list)
    extraction_results: list[LiteratureExtractionResult] = Field(default_factory=list)
    residue_filter_results: list[ResidueFilterResult] = Field(default_factory=list)
    attribution_results: list[LiteratureRefinementResult] = Field(default_factory=list)
    refinement_results: list[LiteratureRefinementResult] = Field(default_factory=list)
    structure_result: StructureParseResult | None = None
    sequence_mapping: SequenceMappingResult | None = None
    spatial_clustering: SpatialClusteringResult | None = None
    fpocket_execution: FpocketExecutionResult | None = None
    match_audits: list[CandidatePocketMatchAudit] = Field(default_factory=list)
    match_results: list[PocketMatchResult] = Field(default_factory=list)
    merging_result: PocketMergingResult | None = None
    descriptor_normalization: DescriptorNormalizationResult | None = None
    ranking_result: PocketRankingResult | None = None
    selected_ranked_pocket: RankedPocket | None = None
    grid_audit: GridGenerationAudit | None = None
    grid_exports: list[FileArtifact] = Field(default_factory=list)
    complete_report: CompletePocketReport | None = None
    report_artifact: FileArtifact | None = None
    warnings: list[WarningRecord] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class AnalysisPipelineResult(BaseModel):
    """Pipeline outcome preserving stage records and partial outputs."""

    job_id: str | None
    stages: list[StageRecord]
    state: AnalysisPipelineState
    report: CompletePocketReport | None = None
    report_artifact: FileArtifact | None = None

    model_config = {"arbitrary_types_allowed": True}


@dataclass
class PipelineDependencies:
    """Dependency-injection bundle for replaceable orchestration stages."""

    settings: AppSettings
    llm_client: LLMClient | None = None
    job_manager: JobManager | None = None
    grobid_client: Any | None = None
    fpocket_runner: Any | None = None
    register_inputs: Callable[[AnalysisPipelineRequest], RegisteredInputs] | None = None
    parse_pdfs: Callable[[RegisteredInputs], list[GrobidParseResult]] | None = None
    clean_articles: Callable[[list[GrobidParseResult]], list[GrobidParseResult]] | None = None
    classify_relevance: Callable[[list[GrobidParseResult]], list[PaperRelevance]] | None = None
    extract_pockets: (
        Callable[[list[GrobidParseResult], list[PaperRelevance]], list[LiteratureExtractionResult]]
        | None
    ) = None
    filter_residues: (
        Callable[[list[LiteratureExtractionResult]], list[ResidueFilterResult]] | None
    ) = None
    attribute_targets: (
        Callable[[list[LiteratureExtractionResult]], list[LiteratureRefinementResult]] | None
    ) = None
    refine_literature: Callable[
        [
            list[GrobidParseResult],
            list[LiteratureExtractionResult],
            list[LiteratureRefinementResult],
        ],
        list[LiteratureRefinementResult],
    ] | None = None
    parse_structure: Callable[[RegisteredInputs], StructureParseResult] | None = None
    map_sequences: Callable[
        [list[LiteratureRefinementResult], StructureParseResult],
        SequenceMappingResult,
    ] | None = None
    cluster_spatial: Callable[
        [SequenceMappingResult, StructureParseResult, list[LiteratureRefinementResult]],
        SpatialClusteringResult,
    ] | None = None
    run_fpocket: Callable[[RegisteredInputs], FpocketExecutionResult] | None = None
    match_pockets: Callable[
        [
            list[LiteratureRefinementResult],
            SequenceMappingResult,
            StructureParseResult,
            list[FpocketCandidate],
        ],
        list[CandidatePocketMatchAudit],
    ] | None = None
    merge_pockets: Callable[
        [list[FpocketCandidate], list[CandidatePocketMatchAudit]],
        PocketMergingResult,
    ] | None = None
    normalize_descriptors: Callable[
        [list[FpocketCandidate]],
        DescriptorNormalizationResult,
    ] | None = None
    rank_candidates: Callable[
        [list[CandidatePocketMatchAudit], PocketMergingResult, DescriptorNormalizationResult],
        PocketRankingResult,
    ] | None = None
    generate_grid: Callable[
        [RankedPocket, PocketMergingResult, StructureParseResult],
        GridGenerationAudit,
    ] | None = None
    export_grid: Callable[[GridGenerationResult, JobWorkspace], list[FileArtifact]] | None = None

    def resolved_job_manager(self) -> JobManager:
        """Return the configured job manager."""

        if self.job_manager is None:
            self.job_manager = JobManager(self.settings)
        return self.job_manager


class AnalysisPipeline:
    """Run the baseline local end-to-end pocket analysis workflow."""

    stage_names: tuple[str, ...] = (
        "validate_and_register_inputs",
        "parse_pdfs_with_grobid",
        "clean_article_text",
        "assess_paper_relevance",
        "extract_literature_pockets",
        "deterministic_residue_filtering",
        "clause_level_target_attribution",
        "refinement",
        "parse_protein_structure",
        "sequence_aware_mapping",
        "spatial_clustering_interface_resolution",
        "run_and_parse_fpocket",
        "match_literature_pockets_to_fpocket",
        "evaluate_and_apply_merges",
        "normalize_descriptors",
        "rank_candidates",
        "generate_final_grid",
        "export_complete_report",
    )

    def __init__(self, dependencies: PipelineDependencies) -> None:
        self.dependencies = dependencies
        self.state = AnalysisPipelineState()
        self.stage_records: list[StageRecord] = []

    def run(self, request: AnalysisPipelineRequest) -> AnalysisPipelineResult:
        """Run all required stages until success or first required-stage failure."""

        failed_stage: str | None = None
        try:
            self._run_required_stages(request)
        except StageExecutionError as error:
            failed_stage = error.stage_name
            self._record_remaining_skips(failed_stage)
        return AnalysisPipelineResult(
            job_id=(
                self.state.registered_inputs.workspace.job_id
                if self.state.registered_inputs is not None
                else request.job_id
            ),
            stages=self.stage_records,
            state=self.state,
            report=self.state.complete_report,
            report_artifact=self.state.report_artifact,
        )

    def _run_required_stages(self, request: AnalysisPipelineRequest) -> None:
        registered = run_stage(
            stage_name="validate_and_register_inputs",
            records=self.stage_records,
            operation=lambda: self._register_inputs(request),
            artifacts=lambda result: [result.structure_artifact, *result.paper_artifacts],
        )
        self.state.registered_inputs = registered

        grobid_results = run_stage(
            stage_name="parse_pdfs_with_grobid",
            records=self.stage_records,
            operation=lambda: self._parse_pdfs(registered),
            artifacts=lambda results: [
                artifact
                for result in results
                for artifact in [result.raw_tei_artifact, result.cleaned_text_artifact]
            ],
            warnings=lambda results: [warning for result in results for warning in result.warnings],
        )
        self.state.grobid_results = grobid_results

        cleaned = run_stage(
            stage_name="clean_article_text",
            records=self.stage_records,
            operation=lambda: self._clean_articles(grobid_results),
            artifacts=lambda results: [result.cleaned_text_artifact for result in results],
            warnings=lambda results: [warning for result in results for warning in result.warnings],
        )
        self.state.grobid_results = cleaned

        relevance = run_stage(
            stage_name="assess_paper_relevance",
            records=self.stage_records,
            operation=lambda: self._classify_relevance(cleaned, request),
        )
        self.state.relevance_results = relevance

        extractions = run_stage(
            stage_name="extract_literature_pockets",
            records=self.stage_records,
            operation=lambda: self._extract_pockets_required(cleaned, relevance, request),
        )
        self.state.extraction_results = extractions

        filtered = run_stage(
            stage_name="deterministic_residue_filtering",
            records=self.stage_records,
            operation=lambda: self._filter_residues(extractions),
        )
        self.state.residue_filter_results = filtered

        attributed = run_stage(
            stage_name="clause_level_target_attribution",
            records=self.stage_records,
            operation=lambda: self._attribute_targets(extractions, request),
        )
        self.state.attribution_results = attributed

        refined = run_stage(
            stage_name="refinement",
            records=self.stage_records,
            operation=lambda: self._refine_literature(cleaned, extractions, attributed, request),
        )
        self.state.refinement_results = refined

        structure = run_stage(
            stage_name="parse_protein_structure",
            records=self.stage_records,
            operation=lambda: self._parse_structure(registered),
            warnings=lambda result: result.warnings,
        )
        self.state.structure_result = structure

        sequence_mapping = run_stage(
            stage_name="sequence_aware_mapping",
            records=self.stage_records,
            operation=lambda: self._map_sequences(refined, structure, request),
            warnings=lambda result: result.warnings,
        )
        self.state.sequence_mapping = sequence_mapping

        spatial = run_stage(
            stage_name="spatial_clustering_interface_resolution",
            records=self.stage_records,
            operation=lambda: self._cluster_spatial(sequence_mapping, structure, refined),
            warnings=lambda result: result.warnings,
        )
        self.state.spatial_clustering = spatial
        self.state.sequence_mapping = sequence_mapping.model_copy(
            update={"mapping_result": spatial.mapping_result}
        )

        fpocket_execution = run_stage(
            stage_name="run_and_parse_fpocket",
            records=self.stage_records,
            operation=lambda: self._run_fpocket(registered),
            artifacts=lambda result: [*result.parse_result.source_files],
            warnings=lambda result: result.parse_result.warnings,
        )
        self.state.fpocket_execution = fpocket_execution

        match_audits = run_stage(
            stage_name="match_literature_pockets_to_fpocket",
            records=self.stage_records,
            operation=lambda: self._match_pockets_required(
                refined,
                self.state.sequence_mapping or sequence_mapping,
                structure,
                fpocket_execution.run_result.candidates,
            ),
            warnings=lambda audits: [
                warning
                for audit in audits
                for warning in audit.match_result.warnings
            ],
        )
        self.state.match_audits = match_audits
        self.state.match_results = [audit.match_result for audit in match_audits]

        merging = run_stage(
            stage_name="evaluate_and_apply_merges",
            records=self.stage_records,
            operation=lambda: self._merge_pockets(
                fpocket_execution.run_result.candidates,
                match_audits,
            ),
            warnings=lambda result: result.warnings,
        )
        self.state.merging_result = merging

        normalization = run_stage(
            stage_name="normalize_descriptors",
            records=self.stage_records,
            operation=lambda: self._normalize_descriptors(fpocket_execution.run_result.candidates),
        )
        self.state.descriptor_normalization = normalization

        ranking = run_stage(
            stage_name="rank_candidates",
            records=self.stage_records,
            operation=lambda: self._rank_candidates(match_audits, merging, normalization),
            warnings=lambda result: [
                warning for ranked in result.ranked_pockets for warning in ranked.warnings
            ],
        )
        if not ranking.ranked_pockets:
            raise StageExecutionError("rank_candidates", "no candidate could be ranked")
        self.state.ranking_result = ranking
        self.state.selected_ranked_pocket = ranking.ranked_pockets[0]

        grid = run_stage(
            stage_name="generate_final_grid",
            records=self.stage_records,
            operation=lambda: self._generate_nonempty_grid(
                ranking.ranked_pockets[0],
                merging,
                structure,
                match_audits,
            ),
            warnings=lambda result: result.warnings,
        )
        self.state.grid_audit = grid

        grid_exports = self._export_grid(grid.result, registered.workspace)
        self.state.grid_exports = grid_exports

        report_artifact = run_stage(
            stage_name="export_complete_report",
            records=self.stage_records,
            operation=lambda: self._build_and_export_report(
                request=request,
                registered=registered,
                structure=structure,
                relevance=relevance,
                refined=refined,
                sequence_mapping=self.state.sequence_mapping or sequence_mapping,
                fpocket_execution=fpocket_execution,
                match_audits=match_audits,
                merging=merging,
                grid=grid,
                grid_exports=grid_exports,
            ),
            artifacts=lambda artifact: [artifact],
        )
        self.state.report_artifact = report_artifact

    def _record_remaining_skips(self, failed_stage: str) -> None:
        try:
            failed_index = self.stage_names.index(failed_stage)
        except ValueError:
            failed_index = -1
        recorded = {record.stage_name for record in self.stage_records}
        for stage_name in self.stage_names[failed_index + 1 :]:
            if stage_name not in recorded:
                record_skipped_stage(
                    stage_name=stage_name,
                    records=self.stage_records,
                    reason=f"required upstream stage failed: {failed_stage}",
                )

    def _register_inputs(self, request: AnalysisPipelineRequest) -> RegisteredInputs:
        if self.dependencies.register_inputs is not None:
            return self.dependencies.register_inputs(request)
        job_manager = self.dependencies.resolved_job_manager()
        workspace = job_manager.create_job(request.job_id)
        structure = job_manager.save_input_file(
            workspace.job_id,
            request.structure_file.filename,
            request.structure_file.content,
            artifact_id=request.structure_file.artifact_id,
        )
        papers = [
            job_manager.save_input_file(
                workspace.job_id,
                paper.filename,
                paper.content,
                artifact_id=paper.artifact_id,
            )
            for paper in request.paper_files
        ]
        return RegisteredInputs(
            workspace=workspace,
            structure_artifact=structure,
            paper_artifacts=papers,
        )

    def _parse_pdfs(self, registered: RegisteredInputs) -> list[GrobidParseResult]:
        if self.dependencies.parse_pdfs is not None:
            return self.dependencies.parse_pdfs(registered)
        grobid_client = self.dependencies.grobid_client or GrobidClient(
            self.dependencies.settings,
            self.dependencies.resolved_job_manager(),
        )
        return [
            grobid_client.process_pdf(registered.workspace.job_id, artifact)
            for artifact in registered.paper_artifacts
        ]

    def _clean_articles(self, results: list[GrobidParseResult]) -> list[GrobidParseResult]:
        if self.dependencies.clean_articles is not None:
            return self.dependencies.clean_articles(results)
        return results

    def _classify_relevance(
        self,
        results: list[GrobidParseResult],
        request: AnalysisPipelineRequest,
    ) -> list[PaperRelevance]:
        if self.dependencies.classify_relevance is not None:
            return self.dependencies.classify_relevance(results)
        if self.dependencies.llm_client is None:
            raise PocketPlatformError("LLM client is required for paper relevance")
        classifier = PaperRelevanceClassifier(
            llm_client=self.dependencies.llm_client,
            settings=self.dependencies.settings.llm,
        )
        return [
            classifier.classify(
                requested_target=request.target_name,
                gene_symbol=request.gene_symbol,
                uniprot_id=request.uniprot_id,
                article=result.article,
            )
            for result in results
        ]

    def _extract_pockets(
        self,
        results: list[GrobidParseResult],
        relevance: list[PaperRelevance],
        request: AnalysisPipelineRequest,
    ) -> list[LiteratureExtractionResult]:
        if self.dependencies.extract_pockets is not None:
            return self.dependencies.extract_pockets(results, relevance)
        if self.dependencies.llm_client is None:
            raise PocketPlatformError("LLM client is required for literature extraction")
        extractor = LiteraturePocketExtractor(
            llm_client=self.dependencies.llm_client,
            settings=self.dependencies.settings.llm,
        )
        relevance_by_paper = {item.paper_id: item for item in relevance}
        return [
            extractor.extract(
                requested_target=request.target_name,
                article=result.article,
                relevance=relevance_by_paper[result.article.metadata.paper_id],
            )
            for result in results
            if relevance_by_paper[result.article.metadata.paper_id].is_relevant
        ]

    def _extract_pockets_required(
        self,
        results: list[GrobidParseResult],
        relevance: list[PaperRelevance],
        request: AnalysisPipelineRequest,
    ) -> list[LiteratureExtractionResult]:
        if not any(item.is_relevant for item in relevance):
            raise PocketPlatformError("no relevant papers with residue-level binding evidence")
        return self._extract_pockets(results, relevance, request)

    def _filter_residues(
        self,
        extractions: list[LiteratureExtractionResult],
    ) -> list[ResidueFilterResult]:
        if self.dependencies.filter_residues is not None:
            return self.dependencies.filter_residues(extractions)
        return [filter_extracted_residues(extraction) for extraction in extractions]

    def _attribute_targets(
        self,
        extractions: list[LiteratureExtractionResult],
        request: AnalysisPipelineRequest,
    ) -> list[LiteratureRefinementResult]:
        if self.dependencies.attribute_targets is not None:
            return self.dependencies.attribute_targets(extractions)
        attributor = ClauseTargetAttributor(
            requested_target=request.target_name,
            target_aliases=request.target_aliases,
            settings=self.dependencies.settings.llm,
            llm_client=self.dependencies.llm_client,
        )
        return [attributor.attribute_extraction(extraction) for extraction in extractions]

    def _refine_literature(
        self,
        grobid_results: list[GrobidParseResult],
        extractions: list[LiteratureExtractionResult],
        attributed: list[LiteratureRefinementResult],
        request: AnalysisPipelineRequest,
    ) -> list[LiteratureRefinementResult]:
        if self.dependencies.refine_literature is not None:
            return self.dependencies.refine_literature(grobid_results, extractions, attributed)
        if self.dependencies.llm_client is None:
            raise PocketPlatformError("LLM client is required for literature refinement")
        articles = {result.article.metadata.paper_id: result.article for result in grobid_results}
        attributed_by_article = {result.article_id: result for result in attributed}
        stage = LiteratureRefinementStage(
            llm_client=self.dependencies.llm_client,
            settings=self.dependencies.settings.llm,
        )
        refined: list[LiteratureRefinementResult] = []
        for extraction in extractions:
            prior = attributed_by_article[extraction.article_id]
            refined.append(
                stage.refine(
                    requested_target=request.target_name,
                    article=articles[extraction.article_id],
                    extraction=extraction,
                    accepted_mentions=prior.accepted_mentions,
                    rejected_mentions=prior.rejected_mentions,
                    target_aliases=request.target_aliases,
                )
            )
        return refined

    def _parse_structure(self, registered: RegisteredInputs) -> StructureParseResult:
        if self.dependencies.parse_structure is not None:
            return self.dependencies.parse_structure(registered)
        parser = StructureParser(self.dependencies.resolved_job_manager())
        return parser.parse_structure(registered.workspace.job_id, registered.structure_artifact)

    def _map_sequences(
        self,
        refined: list[LiteratureRefinementResult],
        structure: StructureParseResult,
        request: AnalysisPipelineRequest,
    ) -> SequenceMappingResult:
        if self.dependencies.map_sequences is not None:
            return self.dependencies.map_sequences(refined, structure)
        mentions = [mention for result in refined for mention in result.accepted_mentions]
        return SequenceMapper(self.dependencies.settings.sequence_mapping).map_residues(
            requested_target=request.target_name,
            refined_mentions=mentions,
            structure=structure,
            target_sequence=request.target_sequence,
            target_sequence_id=request.target_sequence_id,
        )

    def _cluster_spatial(
        self,
        sequence_mapping: SequenceMappingResult,
        structure: StructureParseResult,
        refined: list[LiteratureRefinementResult],
    ) -> SpatialClusteringResult:
        if self.dependencies.cluster_spatial is not None:
            return self.dependencies.cluster_spatial(sequence_mapping, structure, refined)
        pockets = [pocket for result in refined for pocket in result.literature_pockets]
        return SpatialClusterer(self.dependencies.settings.spatial_clustering).cluster(
            mapping_result=sequence_mapping.mapping_result,
            structure=structure,
            literature_pockets=pockets,
        )

    def _run_fpocket(self, registered: RegisteredInputs) -> FpocketExecutionResult:
        if self.dependencies.run_fpocket is not None:
            return self.dependencies.run_fpocket(registered)
        fpocket_runner = self.dependencies.fpocket_runner or build_fpocket_runner(
            self.dependencies.settings,
            self.dependencies.resolved_job_manager(),
        )
        return fpocket_runner.run(
            job_id=registered.workspace.job_id,
            structure_artifact=registered.structure_artifact,
        )

    def _match_pockets(
        self,
        refined: list[LiteratureRefinementResult],
        sequence_mapping: SequenceMappingResult,
        structure: StructureParseResult,
        candidates: list[FpocketCandidate],
    ) -> list[CandidatePocketMatchAudit]:
        if self.dependencies.match_pockets is not None:
            return self.dependencies.match_pockets(refined, sequence_mapping, structure, candidates)
        matcher = PocketMatcher(self.dependencies.settings.pocket_matching)
        audits: list[CandidatePocketMatchAudit] = []
        for pocket in [pocket for result in refined for pocket in result.literature_pockets]:
            result = matcher.match(
                literature_pocket=pocket,
                residue_mappings=sequence_mapping.mapping_result.residue_mappings,
                structure=structure,
                fpocket_candidates=candidates,
            )
            audits.extend(result.accepted_candidates)
            audits.extend(result.rejected_candidates)
        return audits

    def _match_pockets_required(
        self,
        refined: list[LiteratureRefinementResult],
        sequence_mapping: SequenceMappingResult,
        structure: StructureParseResult,
        candidates: list[FpocketCandidate],
    ) -> list[CandidatePocketMatchAudit]:
        audits = self._match_pockets(refined, sequence_mapping, structure, candidates)
        self.state.match_audits = audits
        self.state.match_results = [audit.match_result for audit in audits]
        if not _rankable_match_audits(audits):
            raise PocketPlatformError(
                "no Fpocket candidate had rankable literature-residue contact evidence"
            )
        return audits

    def _merge_pockets(
        self,
        candidates: list[FpocketCandidate],
        audits: list[CandidatePocketMatchAudit],
    ) -> PocketMergingResult:
        if self.dependencies.merge_pockets is not None:
            return self.dependencies.merge_pockets(candidates, audits)
        return MergeEngine(self.dependencies.settings.pocket_merging).merge(
            candidates=candidates,
            match_audits=audits,
        )

    def _normalize_descriptors(
        self,
        candidates: list[FpocketCandidate],
    ) -> DescriptorNormalizationResult:
        if self.dependencies.normalize_descriptors is not None:
            return self.dependencies.normalize_descriptors(candidates)
        return normalize_fpocket_descriptors(candidates)

    def _rank_candidates(
        self,
        audits: list[CandidatePocketMatchAudit],
        merging: PocketMergingResult,
        normalization: DescriptorNormalizationResult,
    ) -> PocketRankingResult:
        if self.dependencies.rank_candidates is not None:
            return self.dependencies.rank_candidates(audits, merging, normalization)
        scorer = RankingScorer(self.dependencies.settings.ranking)
        ranked = [
            scorer.score_merged(audit, normalization)
            for audit in merging.merged_pockets
        ]
        ranked.extend(
            scorer.score_unmerged(audit, normalization)
            for audit in _rankable_match_audits(audits)
        )
        return scorer.score_inputs(
            [
                _scoring_input_from_ranked(item)
                for item in ranked
            ]
        )

    def _generate_grid(
        self,
        selected: RankedPocket,
        merging: PocketMergingResult,
        structure: StructureParseResult,
        match_audits: list[CandidatePocketMatchAudit] | None = None,
    ) -> GridGenerationAudit:
        if self.dependencies.generate_grid is not None:
            return self.dependencies.generate_grid(selected, merging, structure)
        if selected.pocket_kind == "merged":
            merged = next(
                (
                    audit
                    for audit in merging.merged_pockets
                    if audit.merged_pocket.merged_id == selected.pocket_id
                ),
                None,
            )
            if merged is None:
                raise PocketPlatformError("selected merged pocket geometry is missing")
            return self._generate_grid_from_resolved_geometry(
                selected=selected,
                source_reference=_reference_from_merged(merged.merged_pocket),
                alpha_spheres=merged.union_alpha_spheres,
                residues=merged.union_residues,
                structure=structure,
            )
        if match_audits is None:
            raise PocketPlatformError("unmerged grid generation requires match audit geometry")
        audit = next(
            (
                item
                for item in match_audits
                if item.match_result.fpocket_candidate.candidate_id == selected.pocket_id
                and item in _rankable_match_audits(match_audits)
            ),
            None,
        )
        if audit is None:
            raise PocketPlatformError("selected unmerged pocket geometry is missing")
        candidate = audit.match_result.fpocket_candidate
        return self._generate_grid_from_resolved_geometry(
            selected=selected,
            source_reference=_reference_from_candidate(candidate),
            alpha_spheres=candidate.alpha_spheres,
            residues=candidate.residues,
            structure=structure,
        )

    def _generate_grid_from_resolved_geometry(
        self,
        *,
        selected: RankedPocket,
        source_reference: SelectedPocketReference,
        alpha_spheres: list[AlphaSphere],
        residues: list[Any],
        structure: StructureParseResult,
    ) -> GridGenerationAudit:
        protein_atoms = [
            atom
            for record in structure.residue_records
            for atom in record.heavy_atom_coordinates
        ]
        pocket_atoms = _pocket_atoms_for_residues(structure, residues)
        return generate_pocket_grid(
            grid_id=f"{selected.pocket_id}_grid",
            source_pocket=source_reference,
            alpha_spheres=alpha_spheres,
            pocket_heavy_atoms=pocket_atoms,
            protein_heavy_atoms=protein_atoms,
            settings=self.dependencies.settings.grid,
        )

    def _generate_nonempty_grid(
        self,
        selected: RankedPocket,
        merging: PocketMergingResult,
        structure: StructureParseResult,
        match_audits: list[CandidatePocketMatchAudit] | None = None,
    ) -> GridGenerationAudit:
        grid = self._generate_grid(selected, merging, structure, match_audits)
        if grid.final_point_count == 0:
            raise PocketPlatformError("selected pocket produced an empty grid")
        return grid

    def _export_grid(
        self,
        grid: GridGenerationResult,
        workspace: JobWorkspace,
    ) -> list[FileArtifact]:
        if self.dependencies.export_grid is not None:
            return self.dependencies.export_grid(grid, workspace)
        return [
            export_grid_xyz(job_directory=workspace.job_directory, grid=grid),
            export_grid_pdb(job_directory=workspace.job_directory, grid=grid),
            export_grid_csv(job_directory=workspace.job_directory, grid=grid),
        ]

    def _build_and_export_report(
        self,
        *,
        request: AnalysisPipelineRequest,
        registered: RegisteredInputs,
        structure: StructureParseResult,
        relevance: list[PaperRelevance],
        refined: list[LiteratureRefinementResult],
        sequence_mapping: SequenceMappingResult,
        fpocket_execution: FpocketExecutionResult,
        match_audits: list[CandidatePocketMatchAudit],
        merging: PocketMergingResult,
        grid: GridGenerationAudit,
        grid_exports: list[FileArtifact],
    ) -> FileArtifact:
        warnings = [
            warning
            for record in self.stage_records
            for warning in record.warnings
        ]
        generated_files = [*grid_exports]
        report = build_complete_report(
            job_id=registered.workspace.job_id,
            target_name=request.target_name,
            gene_symbol=request.gene_symbol,
            uniprot_id=request.uniprot_id,
            structure_file=registered.structure_artifact,
            paper_files=registered.paper_artifacts,
            workspace=registered.workspace,
            structure=structure.summary,
            paper_relevance=relevance,
            literature_refinement=refined,
            sequence_mapping=sequence_mapping,
            fpocket_execution=fpocket_execution,
            pocket_matches=[audit.match_result for audit in match_audits],
            merge_decisions=[
                proposal_to_decision(proposal) for proposal in merging.pair_evaluations
            ],
            merged_pockets=[audit.merged_pocket for audit in merging.merged_pockets],
            grid_results=[grid.result],
            generated_files=generated_files,
            warnings=warnings,
        )
        content = report.model_dump_json(indent=2).encode("utf-8")
        destination = registered.workspace.directories["report"] / "analysis_report.json"
        try:
            atomic_write_bytes(destination, content)
            artifact = create_file_artifact(
                job_directory=registered.workspace.job_directory,
                saved_path=destination,
                artifact_type="json",
                provenance="complete pocket analysis report",
                artifact_id="report:complete",
                sha256=sha256_bytes(content),
                generated_by="pocket_platform.orchestration",
            )
            add_artifact_to_manifest(registered.workspace.job_directory, artifact)
        except ArtifactWriteError:
            raise
        self.state.complete_report = report
        return artifact


def proposal_to_decision(proposal: Any) -> MergeDecision:
    """Convert pairwise merge proposal audit to the locked decision schema."""

    return MergeDecision(
        decision_id="merge_proposal:" + ":".join(proposal.candidate_ids),
        candidate_ids=list(proposal.candidate_ids),
        should_merge=proposal.should_merge,
        reason=proposal.rejection_reason or "merge criteria satisfied",
        spatially_adjacent=proposal.alpha_sphere_connectivity,
        same_literature_pocket=proposal.same_literature_pocket,
        ligand_validation_only=False,
    )


def _pocket_atoms_for_residues(
    structure: StructureParseResult,
    residues: list[Any],
) -> list[AtomCoordinate]:
    residue_keys = {
        (
            residue.chain_id or "",
            residue.residue_number,
            residue.insertion_code,
            residue.residue_name,
        )
        for residue in residues
    }
    return [
        atom
        for record in structure.residue_records
        if (
            record.identity.chain_id or "",
            record.identity.residue_number,
            record.identity.insertion_code,
            record.identity.residue_name,
        )
        in residue_keys
        for atom in record.heavy_atom_coordinates
    ]


def _reference_from_candidate(candidate: FpocketCandidate) -> SelectedPocketReference:
    return SelectedPocketReference(
        kind="unmerged",
        selected_result_id=candidate.candidate_id,
        source_component_ids=[candidate.candidate_id],
        chain_ids=[
            residue.chain_id
            for residue in candidate.residues
            if residue.chain_id is not None
        ],
        source_files=[candidate.pocket_atom_file, *candidate.source_files],
        provenance="selected_unmerged_fpocket_candidate",
    )


def _reference_from_merged(merged: MergedPocket) -> SelectedPocketReference:
    return SelectedPocketReference(
        kind="merged",
        selected_result_id=merged.merged_id,
        source_component_ids=[
            candidate.candidate_id for candidate in merged.component_candidates
        ],
        chain_ids=[
            residue.chain_id
            for candidate in merged.component_candidates
            for residue in candidate.residues
            if residue.chain_id is not None
        ],
        source_files=[
            artifact
            for candidate in merged.component_candidates
            for artifact in [candidate.pocket_atom_file, *candidate.source_files]
        ],
        provenance="selected_merged_fpocket_candidate",
    )


def _rankable_match_audits(
    audits: list[CandidatePocketMatchAudit],
) -> list[CandidatePocketMatchAudit]:
    """Return accepted plus contact-bearing threshold-failed candidate audits."""

    return [audit for audit in audits if _is_rankable_match_audit(audit)]


def _is_rankable_match_audit(audit: CandidatePocketMatchAudit) -> bool:
    if audit.accepted:
        return True
    if audit.match_result.metrics.matched_literature_residue_count <= 0:
        return False
    return audit.rejection_reason in {
        "jaccard_below_threshold",
        "residue_to_pocket_distance_above_threshold",
    }


def _scoring_input_from_ranked(ranked: RankedPocket) -> Any:
    from pocket_platform.ranking.scorer import ScoringInput

    values = {component.name: component.raw_value for component in ranked.components}
    return ScoringInput(
        pocket_id=ranked.pocket_id,
        pocket_kind=ranked.pocket_kind,
        literature_recall=values.get("literature_recall"),
        candidate_precision=values.get("candidate_precision"),
        jaccard_similarity=values.get("jaccard_similarity"),
        mapping_quality=values.get("mapping_quality"),
        evidence_completeness=values.get("evidence_completeness"),
        fpocket_score=values.get("fpocket_score"),
        druggability_score=values.get("druggability_score"),
        mapping_ambiguity_remains=any(
            warning.code == "mapping_ambiguity_remains" for warning in ranked.warnings
        ),
        fpocket_descriptors_incomplete=any(
            warning.code == "fpocket_descriptors_incomplete" for warning in ranked.warnings
        ),
        provenance=ranked.provenance,
    )
