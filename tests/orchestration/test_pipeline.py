from pathlib import Path

from pocket_platform.config import AppSettings, FileInputSettings, GridSettings
from pocket_platform.fpocket.parser import FpocketParseResult
from pocket_platform.fpocket.runner import FpocketExecutionResult
from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
    load_manifest,
    sha256_bytes,
)
from pocket_platform.mapping.sequence_mapper import SequenceMappingResult
from pocket_platform.mapping.spatial_clustering import SpatialClusteringResult
from pocket_platform.matching.pocket_matcher import CandidatePocketMatchAudit
from pocket_platform.matching.residue_contact import ResidueContactAudit
from pocket_platform.merging.merge_engine import PocketMergingResult
from pocket_platform.orchestration.pipeline import (
    AnalysisPipeline,
    AnalysisPipelineRequest,
    InputFilePayload,
    PipelineDependencies,
    RegisteredInputs,
)
from pocket_platform.schemas.common import (
    AtomCoordinate,
    EvidenceSpan,
    FileArtifact,
    ResidueIdentity,
)
from pocket_platform.schemas.fpocket import (
    AlphaSphere,
    FpocketCandidate,
    FpocketDescriptorSet,
    FpocketRunResult,
)
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureExtractionResult,
    LiteratureRefinementResult,
    PaperMetadata,
    PaperRelevance,
    StructuredArticle,
    StructuredSection,
)
from pocket_platform.schemas.mapping import (
    CandidateResidueMapping,
    MappingResult,
    SequenceAlignmentSummary,
)
from pocket_platform.schemas.matching import (
    InterfacePocketMapping,
    PocketMatchMetrics,
    PocketMatchResult,
    ResiduePocketContact,
)
from pocket_platform.schemas.structure import (
    ChainSequence,
    ProteinStructureSummary,
    StructureMetadata,
    StructureResidue,
)
from pocket_platform.structure.parser import ParsedResidueRecord, StructureParseResult


def test_successful_full_fake_pipeline_preserves_report_and_manifest(tmp_path: Path) -> None:
    pipeline = AnalysisPipeline(success_dependencies(tmp_path))

    result = pipeline.run(request())

    assert result.report is not None
    assert result.report_artifact is not None
    assert [stage.status for stage in result.stages] == ["succeeded"] * len(pipeline.stage_names)
    assert result.report.summary.retained_target_residue_count == 2
    assert result.report.summary.mapped_residue_count == 2
    assert result.report.summary.fpocket_candidate_count == 2
    assert result.report.summary.merged_pocket_count == 1
    assert result.report.summary.selected_pocket_count == 1
    assert result.report.summary.generated_file_count == 3
    assert result.report.pocket_matches
    assert result.state.ranking_result is not None
    assert result.state.ranking_result.ranked_pockets[0].score_label == "score_not_probability"
    assert result.report.grid_results[0].points
    assert not any(artifact.path.is_absolute() for artifact in load_manifest(job_dir(result)))


def test_mapping_ambiguity_is_preserved_in_partial_outputs(tmp_path: Path) -> None:
    deps = success_dependencies(tmp_path)
    deps.map_sequences = lambda refined, structure: sequence_mapping(ambiguous=True)
    pipeline = AnalysisPipeline(deps)

    result = pipeline.run(request())

    assert result.report is not None
    assert result.report.summary.ambiguous_residue_count == 1
    assert result.report.mapping_result.residue_mappings[0].is_ambiguous is True


def test_successful_merge_and_missing_descriptor_ranking_warning(tmp_path: Path) -> None:
    pipeline = AnalysisPipeline(success_dependencies(tmp_path, missing_descriptors=True))

    result = pipeline.run(request())

    assert result.state.merging_result is not None
    assert result.state.merging_result.merged_pockets
    assert result.state.ranking_result is not None
    warning_codes = {
        warning.code
        for ranked in result.state.ranking_result.ranked_pockets
        for warning in ranked.warnings
    }
    assert "ranking_components_unavailable" in warning_codes


def test_unmerged_selected_pocket_generates_grid_without_fake_merge(tmp_path: Path) -> None:
    deps = success_dependencies(tmp_path)
    deps.merge_pockets = lambda candidates, audits: PocketMergingResult()
    pipeline = AnalysisPipeline(deps)

    result = pipeline.run(request())

    assert result.report is not None
    assert result.state.selected_ranked_pocket is not None
    assert result.state.selected_ranked_pocket.pocket_kind == "unmerged"
    assert result.state.grid_audit is not None
    source = result.state.grid_audit.result.source_pocket
    assert source.kind == "unmerged"
    assert source.source_component_ids == [result.state.selected_ranked_pocket.pocket_id]


def test_threshold_failed_contact_candidates_are_preserved_and_rankable(
    tmp_path: Path,
) -> None:
    deps = success_dependencies(tmp_path)
    deps.merge_pockets = lambda candidates, audits: PocketMergingResult()
    deps.match_pockets = diagnostic_match_pockets

    result = AnalysisPipeline(deps).run(request())

    assert result.report is not None
    assert result.state.match_audits
    assert result.state.match_audits[0].accepted is False
    assert result.state.match_audits[0].rejection_reason == "jaccard_below_threshold"
    assert result.state.ranking_result is not None
    assert result.state.ranking_result.ranked_pockets[0].pocket_id == "pocket1"
    assert result.state.grid_audit is not None
    assert result.state.selected_ranked_pocket is not None
    assert result.state.selected_ranked_pocket.pocket_kind == "unmerged"
    assert deps.settings.pocket_matching.pocket_jaccard_threshold == 0.50


def test_zero_contact_candidates_still_fail_after_preserving_rejected_audits(
    tmp_path: Path,
) -> None:
    deps = success_dependencies(tmp_path)
    deps.match_pockets = zero_contact_match_pockets

    result = AnalysisPipeline(deps).run(request())

    assert stage_record(result, "match_literature_pockets_to_fpocket").status == "failed"
    assert result.state.match_audits
    assert result.state.match_audits[0].rejection_reason == "no_matching_literature_residues"
    assert result.state.ranking_result is None
    assert stage_record(result, "rank_candidates").status == "skipped"


def test_pipeline_output_is_deterministic(tmp_path: Path) -> None:
    first = AnalysisPipeline(success_dependencies(tmp_path / "a")).run(request("job-a"))
    second = AnalysisPipeline(success_dependencies(tmp_path / "b")).run(request("job-b"))

    assert [stage.stage_name for stage in first.stages] == [
        stage.stage_name for stage in second.stages
    ]
    assert first.report is not None
    assert second.report is not None
    assert first.report.summary == second.report.summary
    assert first.state.selected_ranked_pocket is not None
    assert second.state.selected_ranked_pocket is not None
    assert (
        first.state.selected_ranked_pocket.pocket_id
        == second.state.selected_ranked_pocket.pocket_id
    )


def success_dependencies(
    tmp_path: Path,
    *,
    missing_descriptors: bool = False,
) -> PipelineDependencies:
    settings = AppSettings(
        file_inputs=FileInputSettings(job_root_directory=tmp_path / "jobs"),
        grid=GridSettings(
            grid_spacing_angstrom=1.0,
            convex_hull_enabled=False,
            van_der_waals_clash_filtering_enabled=False,
            maximum_grid_points=10_000,
        ),
    )
    deps = PipelineDependencies(settings=settings)
    deps.parse_pdfs = fake_parse_pdfs
    deps.classify_relevance = lambda results: [relevance(True)]
    deps.extract_pockets = lambda results, relevances: [extraction(relevances[0])]
    deps.attribute_targets = lambda extractions: [refinement()]
    deps.refine_literature = lambda grobid, extractions, attributed: attributed
    deps.parse_structure = fake_parse_structure
    deps.map_sequences = lambda refined, structure: sequence_mapping()
    deps.cluster_spatial = fake_spatial_cluster
    deps.run_fpocket = lambda registered: fake_fpocket_execution(
        registered,
        missing_descriptors=missing_descriptors,
    )
    deps.match_pockets = fake_match_pockets
    return deps


def request(job_id: str = "job1") -> AnalysisPipelineRequest:
    return AnalysisPipelineRequest(
        job_id=job_id,
        target_name="TARGET",
        structure_file=InputFilePayload(filename="target.pdb", content=pdb_bytes()),
        paper_files=[InputFilePayload(filename="paper.pdf", content=b"%PDF-1.7\n")],
    )


def fake_parse_pdfs(registered: RegisteredInputs) -> list[object]:
    from pocket_platform.literature.grobid_client import GrobidParseResult

    raw = save_artifact(
        registered.workspace.job_directory,
        "grobid",
        "paper.tei.xml",
        b"<TEI/>",
        "tei_xml",
        "grobid:tei",
    )
    cleaned = save_artifact(
        registered.workspace.job_directory,
        "literature",
        "paper.cleaned.txt",
        b"cleaned",
        "cleaned_text",
        "literature:cleaned",
    )
    return [
        GrobidParseResult(
            article=article(),
            raw_tei_artifact=raw,
            cleaned_text_artifact=cleaned,
        )
    ]


def fake_parse_structure(registered: RegisteredInputs) -> StructureParseResult:
    source_id = registered.structure_artifact.artifact_id or str(registered.structure_artifact.path)
    residues = [
        structure_residue("LYS", 85, 0.0),
        structure_residue("ASP", 133, 2.0),
    ]
    records = [
        parsed_record("LYS", 85, 0.0),
        parsed_record("ASP", 133, 2.0),
    ]
    return StructureParseResult(
        summary=ProteinStructureSummary(
            metadata=StructureMetadata(file_format="pdb", source_artifact_id=source_id),
            chains=[ChainSequence(chain_id="A", sequence="KD")],
            residues=residues,
        ),
        source_artifact=registered.structure_artifact,
        model_ids=["1"],
        residue_records=records,
    )


def fake_spatial_cluster(
    mapping: SequenceMappingResult,
    structure: StructureParseResult,
    refined: list[LiteratureRefinementResult],
) -> SpatialClusteringResult:
    return SpatialClusteringResult(mapping_result=mapping.mapping_result)


def fake_fpocket_execution(
    registered: RegisteredInputs,
    *,
    missing_descriptors: bool,
) -> FpocketExecutionResult:
    output = save_artifact(
        registered.workspace.job_directory,
        "fpocket",
        "target_out",
        b"",
        "fpocket_output_directory",
        "fpocket:output_directory",
    )
    candidates = [
        fpocket_candidate("pocket1", 0.0, score=None if missing_descriptors else 10.0),
        fpocket_candidate("pocket2", 2.0, score=None if missing_descriptors else 20.0),
    ]
    run = FpocketRunResult(
        command=["fpocket", "-f", str(registered.structure_artifact.path)],
        return_code=0,
        output_directory=output,
        candidates=candidates,
    )
    return FpocketExecutionResult(
        run_result=run,
        parse_result=FpocketParseResult(candidates=candidates, source_files=[output]),
        duration_seconds=0.01,
    )


def fake_match_pockets(
    refined: list[LiteratureRefinementResult],
    mapping: SequenceMappingResult,
    structure: StructureParseResult,
    candidates: list[FpocketCandidate],
) -> list[CandidatePocketMatchAudit]:
    pocket = refined[0].literature_pockets[0]
    return [
        match_audit(candidates[0], pocket, "m1", ["m1", "m2"]),
        match_audit(candidates[1], pocket, "m2", ["m1", "m2"]),
    ]


def diagnostic_match_pockets(
    refined: list[LiteratureRefinementResult],
    mapping: SequenceMappingResult,
    structure: StructureParseResult,
    candidates: list[FpocketCandidate],
) -> list[CandidatePocketMatchAudit]:
    _ = (mapping, structure)
    pocket = refined[0].literature_pockets[0]
    return [
        match_audit(
            candidates[0],
            pocket,
            "m1",
            ["m1", "m2"],
            accepted=False,
            rejection_reason="jaccard_below_threshold",
            jaccard_similarity=0.10,
        )
    ]


def zero_contact_match_pockets(
    refined: list[LiteratureRefinementResult],
    mapping: SequenceMappingResult,
    structure: StructureParseResult,
    candidates: list[FpocketCandidate],
) -> list[CandidatePocketMatchAudit]:
    _ = (mapping, structure)
    pocket = refined[0].literature_pockets[0]
    return [
        match_audit(
            candidates[0],
            pocket,
            "",
            ["m1", "m2"],
            accepted=False,
            rejection_reason="no_matching_literature_residues",
            jaccard_similarity=0.0,
        )
    ]


def save_artifact(
    job_directory: Path,
    subdir: str,
    filename: str,
    content: bytes,
    artifact_type: str,
    artifact_id: str,
) -> FileArtifact:
    path = job_directory / subdir / filename
    atomic_write_bytes(path, content)
    artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=path,
        artifact_type=artifact_type,
        provenance="test",
        artifact_id=artifact_id,
        sha256=sha256_bytes(content),
        generated_by="test",
    )
    add_artifact_to_manifest(job_directory, artifact)
    return artifact


def article() -> StructuredArticle:
    return StructuredArticle(
        metadata=PaperMetadata(paper_id="paper1", title="Paper"),
        sections=[
            StructuredSection(
                section_id="s1",
                title="Results",
                text="Lys85 and Asp133 bind.",
            )
        ],
        source_artifact_id="grobid:tei",
    )


def relevance(is_relevant: bool) -> PaperRelevance:
    return PaperRelevance(
        paper_id="paper1",
        is_relevant=is_relevant,
        target_matches=is_relevant,
        contains_residue_level_binding_evidence=is_relevant,
        confidence=0.9,
        evidence=[EvidenceSpan(text="Lys85 binds.", source_id="paper1")] if is_relevant else [],
    )


def extraction(paper_relevance: PaperRelevance) -> LiteratureExtractionResult:
    return LiteratureExtractionResult(
        article_id="paper1",
        relevance=paper_relevance,
        pockets=[literature_pocket()],
    )


def refinement() -> LiteratureRefinementResult:
    mentions = mentions_for_pocket()
    return LiteratureRefinementResult(
        article_id="paper1",
        requested_target="TARGET",
        accepted_mentions=mentions,
        rejected_mentions=[],
        literature_pockets=[literature_pocket()],
    )


def literature_pocket() -> ExtractedLiteraturePocket:
    return ExtractedLiteraturePocket(
        pocket_id="lit1",
        name="site",
        evidence=[EvidenceSpan(text="Lys85 and Asp133 bind.", source_id="paper1")],
        residue_mentions=mentions_for_pocket(),
    )


def mentions_for_pocket() -> list[ExtractedResidueMention]:
    return [
        mention("m1", "LYS", 85),
        mention("m2", "ASP", 133),
    ]


def mention(mention_id: str, residue_name: str, residue_number: int) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=mention_id,
        residue=ResidueIdentity(residue_name=residue_name, residue_number=residue_number),
        source_notation=f"{residue_name.title()}{residue_number}",
        attributed_target="TARGET",
        confidence=0.9,
        evidence=EvidenceSpan(
            text=f"{residue_name.title()}{residue_number} binds.",
            source_id="paper1",
        ),
    )


def sequence_mapping(*, ambiguous: bool = False) -> SequenceMappingResult:
    mappings = [
        candidate_mapping(mentions_for_pocket()[0], "LYS", 85),
        candidate_mapping(mentions_for_pocket()[1], "ASP", 133),
    ]
    if ambiguous:
        from pocket_platform.schemas.mapping import ResolvedResidueMapping

        ambiguous_mapping = ResolvedResidueMapping(
            source_mention=mentions_for_pocket()[0],
            candidates=[
                mappings[0],
                candidate_mapping(mentions_for_pocket()[0], "LYS", 85, chain_id="B"),
            ],
            is_ambiguous=True,
            ambiguity_reason="equivalent chains",
        )
        resolved = [ambiguous_mapping]
    else:
        from pocket_platform.schemas.mapping import ResolvedResidueMapping

        resolved = [
            ResolvedResidueMapping(
                source_mention=mapping.source_mention,
                candidates=[mapping],
                selected_candidate=mapping,
            )
            for mapping in mappings
        ]
    return SequenceMappingResult(
        mapping_result=MappingResult(residue_mappings=resolved),
        unmatched_mentions=[],
    )


def candidate_mapping(
    source: ExtractedResidueMention,
    residue_name: str,
    residue_number: int,
    chain_id: str = "A",
) -> CandidateResidueMapping:
    return CandidateResidueMapping(
        source_mention=source,
        mapped_residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id=chain_id,
        ),
        alignment=SequenceAlignmentSummary(
            target_sequence_id="TARGET",
            chain_id=chain_id,
            sequence_identity=1.0,
            coverage=1.0,
            gaps=0,
            method="test",
        ),
        confidence=0.9,
        method="test",
    )


def match_audit(
    candidate: FpocketCandidate,
    pocket: ExtractedLiteraturePocket,
    matched_mention: str,
    denominator: list[str],
    *,
    accepted: bool = True,
    rejection_reason: str | None = None,
    jaccard_similarity: float = 1.0,
) -> CandidatePocketMatchAudit:
    residue = candidate.residues[0]
    residue_audits = [
        residue_audit(candidate, mention_id, residue, mention_id == matched_mention)
        for mention_id in denominator
    ]
    metrics = PocketMatchMetrics(
        literature_recall=0.0 if not matched_mention else 0.5,
        candidate_precision=1.0,
        jaccard_similarity=jaccard_similarity,
        mean_residue_to_pocket_distance_angstrom=0.0,
        ranking_score=None,
        literature_residue_denominator=2,
        matched_literature_residue_count=0 if not matched_mention else 1,
        denominator_basis="successfully_mapped_residues",
        denominator_source_ids=denominator,
    )
    result = PocketMatchResult(
        match_id=f"lit1:{candidate.candidate_id}",
        interface_mapping=InterfacePocketMapping(
            literature_pocket=pocket,
            clusters=[],
            participating_chains=["A"],
            is_resolved=True,
        ),
        fpocket_candidate=candidate,
        contacts=[audit.contact for audit in residue_audits if audit.is_match],
        metrics=metrics,
    )
    return CandidatePocketMatchAudit(
        match_result=result,
        accepted=accepted,
        rejection_reason=rejection_reason,
        residue_audits=residue_audits,
        evidence_completeness=1.0,
        mapping_quality=1.0,
    )


def residue_audit(
    candidate: FpocketCandidate,
    mention_id: str,
    residue: ResidueIdentity,
    is_match: bool,
) -> ResidueContactAudit:
    return ResidueContactAudit(
        contact=ResiduePocketContact(
            residue=residue,
            candidate_id=candidate.candidate_id,
            contact_fraction=1.0 if is_match else 0.0,
            minimum_distance_angstrom=0.0 if is_match else 10.0,
        ),
        source_mention_id=mention_id,
        source_notation=mention_id,
        mapping_confidence=1.0,
        evidence_text="evidence",
        heavy_atom_count=1,
        contacting_heavy_atom_count=1 if is_match else 0,
        is_match=is_match,
        rejection_reason=None if is_match else "no_contact",
    )


def fpocket_candidate(candidate_id: str, x: float, score: float | None) -> FpocketCandidate:
    residue_name = "LYS" if candidate_id == "pocket1" else "ASP"
    residue_number = 85 if candidate_id == "pocket1" else 133
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(
            score=score,
            druggability_score=None,
            descriptor_source_artifact_id=f"{candidate_id}:info",
            missing_descriptor_reasons={"druggability_score": "missing"},
        ),
        residues=[
            ResidueIdentity(
                residue_name=residue_name,
                residue_number=residue_number,
                chain_id="A",
            )
        ],
        alpha_spheres=[
            AlphaSphere(
                sphere_id=f"{candidate_id}:s1",
                center=AtomCoordinate(x=x, y=0.0, z=0.0),
                radius_angstrom=1.5,
            )
        ],
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
    )


def structure_residue(residue_name: str, residue_number: int, x: float) -> StructureResidue:
    return StructureResidue(
        identity=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id="A",
        ),
        representative_coordinate=AtomCoordinate(x=x, y=0.0, z=0.0),
        atom_count=1,
    )


def parsed_record(residue_name: str, residue_number: int, x: float) -> ParsedResidueRecord:
    return ParsedResidueRecord(
        model_id="1",
        identity=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id="A",
        ),
        heavy_atom_coordinates=[AtomCoordinate(x=x, y=10.0, z=10.0, element="C")],
        centroid_coordinate=AtomCoordinate(x=x, y=10.0, z=10.0),
        original_numbering=str(residue_number),
    )


def pdb_bytes() -> bytes:
    return (
        b"ATOM      1  CA  LYS A  85       0.000   0.000   0.000  1.00 20.00           C\n"
        b"END\n"
    )


def job_dir(result: object) -> Path:
    assert result.state.registered_inputs is not None
    return result.state.registered_inputs.workspace.job_directory


def stage_record(result: object, stage_name: str) -> object:
    return next(stage for stage in result.stages if stage.stage_name == stage_name)
