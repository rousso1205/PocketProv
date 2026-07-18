from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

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
    LiteratureRefinementResult,
    PaperRelevance,
)
from pocket_platform.schemas.mapping import (
    CandidateResidueMapping,
    MappingResult,
    ResolvedResidueMapping,
    SequenceAlignmentSummary,
)
from pocket_platform.schemas.matching import MergeDecision, MergedPocket, PocketMatchMetrics
from pocket_platform.schemas.report import AnalysisJob, CompletePocketReport, ReportSummary
from pocket_platform.schemas.structure import (
    ChainSequence,
    ProteinStructureSummary,
    StructureMetadata,
    StructureResidue,
)


def artifact(
    path: str,
    artifact_type: str = "text",
    artifact_id: str | None = None,
) -> FileArtifact:
    return FileArtifact(
        path=Path(path),
        artifact_type=artifact_type,
        provenance="test",
        artifact_id=artifact_id,
    )


def mention() -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id="m1",
        residue=ResidueIdentity(residue_name="LYS", residue_number=85),
        source_notation="Lys85",
        attributed_target="GSK3B",
        confidence=0.9,
        evidence=EvidenceSpan(text="Lys85 binds morin.", source_id="paper1"),
    )


def candidate_mapping(chain_id: str) -> CandidateResidueMapping:
    source = mention()
    return CandidateResidueMapping(
        source_mention=source,
        mapped_residue=ResidueIdentity(residue_name="LYS", residue_number=85, chain_id=chain_id),
        alignment=SequenceAlignmentSummary(
            target_sequence_id="GSK3B",
            chain_id=chain_id,
            sequence_identity=0.99,
            coverage=0.95,
            gaps=0,
            method="global_pairwise",
        ),
        confidence=0.9,
        method="sequence_alignment",
    )


def descriptors() -> FpocketDescriptorSet:
    return FpocketDescriptorSet(descriptor_source_artifact_id="fpocket_info")


def metrics(recall: float = 0.0, matched: int = 0, denominator: int = 0) -> PocketMatchMetrics:
    return PocketMatchMetrics(
        literature_recall=recall,
        candidate_precision=0.0,
        jaccard_similarity=0.0,
        ranking_score=0.0,
        literature_residue_denominator=denominator,
        matched_literature_residue_count=matched,
        denominator_basis="successfully_mapped_residues",
        denominator_source_ids=["m1"],
    )


def fpocket_candidate(candidate_id: str) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=descriptors(),
        residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
        alpha_spheres=[
            AlphaSphere(
                sphere_id=f"{candidate_id}_s1",
                center=AtomCoordinate(x=1.0, y=2.0, z=3.0),
                radius_angstrom=1.4,
            )
        ],
        pocket_atom_file=artifact(f"{candidate_id}_atm.pdb", "pdb"),
    )


def test_ambiguous_mapping_preserves_all_candidates_and_selects_none() -> None:
    mapping = ResolvedResidueMapping(
        source_mention=mention(),
        candidates=[candidate_mapping("A"), candidate_mapping("B")],
        is_ambiguous=True,
        ambiguity_reason="equivalent chains",
    )

    assert len(mapping.candidates) == 2
    assert mapping.selected_candidate is None


def test_ambiguous_mapping_requires_reason() -> None:
    with pytest.raises(ValidationError):
        ResolvedResidueMapping(
            source_mention=mention(),
            candidates=[candidate_mapping("A"), candidate_mapping("B")],
            is_ambiguous=True,
        )


def test_ambiguous_mapping_with_selected_candidate_is_invalid() -> None:
    selected = candidate_mapping("A")
    with pytest.raises(ValidationError):
        ResolvedResidueMapping(
            source_mention=mention(),
            candidates=[selected, candidate_mapping("B")],
            selected_candidate=selected,
            is_ambiguous=True,
            ambiguity_reason="equivalent chains",
        )


def test_resolved_selected_candidate_must_be_in_candidates() -> None:
    with pytest.raises(ValidationError):
        ResolvedResidueMapping(
            source_mention=mention(),
            candidates=[candidate_mapping("A")],
            selected_candidate=candidate_mapping("B"),
            is_ambiguous=False,
        )


def test_mapping_insertion_code_survives_mapping_models() -> None:
    source = ExtractedResidueMention(
        mention_id="m133a",
        residue=ResidueIdentity(residue_name="ASP", residue_number=133, insertion_code="A"),
        source_notation="Asp133A",
        attributed_target="GSK3B",
        confidence=0.9,
        evidence=EvidenceSpan(text="Asp133A contacts ligand.", source_id="paper1"),
    )
    candidate = CandidateResidueMapping(
        source_mention=source,
        mapped_residue=ResidueIdentity(
            residue_name="ASP",
            residue_number=133,
            chain_id="A",
            insertion_code="A",
        ),
        alignment=SequenceAlignmentSummary(
            target_sequence_id="GSK3B",
            chain_id="A",
            sequence_identity=0.99,
            coverage=0.95,
            gaps=0,
            method="global_pairwise",
        ),
        confidence=0.9,
        method="sequence_alignment",
    )

    resolved = ResolvedResidueMapping(
        source_mention=source,
        candidates=[candidate],
        selected_candidate=candidate,
    )

    assert resolved.source_mention.residue.insertion_code == "A"
    assert resolved.candidates[0].mapped_residue.insertion_code == "A"
    assert resolved.selected_candidate is not None
    assert resolved.selected_candidate.mapped_residue.insertion_code == "A"


def test_missing_fpocket_metrics_remain_none_and_score_is_not_probability() -> None:
    descriptors = FpocketDescriptorSet(descriptor_source_artifact_id="fpocket_info")

    assert descriptors.score is None
    assert descriptors.druggability_score is None
    assert descriptors.score_label == "score_not_probability"


@pytest.mark.parametrize("bad_label", ["probability", "confidence", "likelihood"])
def test_fpocket_score_label_rejects_probability_terms(bad_label: str) -> None:
    with pytest.raises(ValidationError):
        FpocketDescriptorSet(
            descriptor_source_artifact_id="fpocket_info",
            score_label=bad_label,
        )


def test_fpocket_parsed_zero_is_valid_without_invention() -> None:
    parsed = FpocketDescriptorSet(
        score=0.0,
        druggability_score=0.0,
        volume=0.0,
        alpha_sphere_count=0,
        mean_alpha_sphere_radius=0.0,
        descriptor_source_artifact_id="fpocket_info",
    )

    assert parsed.score == 0.0


def test_fpocket_missing_without_source_requires_reasons() -> None:
    with pytest.raises(ValidationError):
        FpocketDescriptorSet()


def test_fpocket_candidate_requires_provenance_for_atom_file() -> None:
    candidate = FpocketCandidate(
        candidate_id="pocket1",
        descriptors=descriptors(),
        residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
        alpha_spheres=[
            AlphaSphere(
                sphere_id="s1",
                center=AtomCoordinate(x=1.0, y=2.0, z=3.0),
                radius_angstrom=1.4,
            )
        ],
        pocket_atom_file=artifact("pocket1_atm.pdb", "pdb"),
    )

    assert candidate.pocket_atom_file.provenance == "test"


def test_analysis_job_requires_at_least_one_paper() -> None:
    with pytest.raises(ValidationError):
        AnalysisJob(
            job_id="job1",
            target_name="GSK3B",
            structure_file=artifact("6ae3.pdb", "pdb"),
            paper_files=[],
            created_at=datetime.now(),
        )


def test_minimal_report_building_blocks_are_schema_valid() -> None:
    relevance = PaperRelevance(
        paper_id="paper1",
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        confidence=0.9,
    )
    pocket = ExtractedLiteraturePocket(
        pocket_id="lit1",
        name="ATP site",
        evidence=[EvidenceSpan(text="ATP-site residues include Lys85.", source_id="paper1")],
        residue_mentions=[mention()],
    )
    run = FpocketRunResult(
        command=["fpocket", "-f", "6ae3.pdb"],
        return_code=0,
        output_directory=artifact("6ae3_out", "directory", artifact_id="fpocket_out"),
    )

    assert relevance.is_relevant
    assert pocket.information_type == "literature_supported"
    assert run.command[0] == "fpocket"


@pytest.mark.parametrize("bad_label", ["probability", "confidence", "likelihood"])
def test_ranking_score_label_rejects_probability_terms(bad_label: str) -> None:
    with pytest.raises(ValidationError):
        PocketMatchMetrics(
            literature_recall=0.0,
            literature_residue_denominator=0,
            matched_literature_residue_count=0,
            denominator_basis="retained_target_residues",
            ranking_score_label=bad_label,
        )


def test_recall_denominator_contract_is_validated() -> None:
    valid = PocketMatchMetrics(
        literature_recall=0.5,
        literature_residue_denominator=4,
        matched_literature_residue_count=2,
        denominator_basis="successfully_mapped_residues",
        denominator_source_ids=["m1", "m2", "m3", "m4"],
    )

    assert valid.literature_recall == 0.5

    with pytest.raises(ValidationError):
        PocketMatchMetrics(
            literature_recall=0.75,
            literature_residue_denominator=4,
            matched_literature_residue_count=2,
            denominator_basis="successfully_mapped_residues",
        )

    with pytest.raises(ValidationError):
        PocketMatchMetrics(
            literature_recall=0.1,
            literature_residue_denominator=0,
            matched_literature_residue_count=0,
            denominator_basis="retained_target_residues",
        )


def test_merged_pocket_component_ids_must_match_decision() -> None:
    pocket_a = fpocket_candidate("pocket7")
    pocket_b = fpocket_candidate("pocket11")
    decision = MergeDecision(
        decision_id="merge1",
        candidate_ids=["pocket7", "pocket11"],
        should_merge=True,
        reason="fragmented ATP pocket",
        spatially_adjacent=True,
        same_literature_pocket=True,
    )

    merged = MergedPocket(
        merged_id="merged1",
        component_candidates=[pocket_a, pocket_b],
        merge_decision=decision,
        metrics=metrics(),
    )

    assert {candidate.candidate_id for candidate in merged.component_candidates} == {
        "pocket7",
        "pocket11",
    }


@pytest.mark.parametrize(
    ("decision_ids", "component_ids"),
    [
        (["pocket7", "pocket11"], ["pocket7"]),
        (["pocket7", "pocket11"], ["pocket7", "pocket11", "pocket12"]),
        (["pocket7", "pocket7"], ["pocket7"]),
        (["pocket7", "pocket11"], ["pocket7", "pocket7"]),
    ],
)
def test_invalid_merged_pocket_component_ids_are_rejected(
    decision_ids: list[str],
    component_ids: list[str],
) -> None:
    decision = MergeDecision(
        decision_id="merge1",
        candidate_ids=decision_ids,
        should_merge=True,
        reason="fragmented ATP pocket",
        spatially_adjacent=True,
        same_literature_pocket=True,
    )

    with pytest.raises(ValidationError):
        components = [fpocket_candidate(candidate_id) for candidate_id in component_ids]
        MergedPocket(
            merged_id="merged1",
            component_candidates=components,
            merge_decision=decision,
            metrics=metrics(),
        )


def structure_summary() -> ProteinStructureSummary:
    return ProteinStructureSummary(
        metadata=StructureMetadata(
            structure_id="6AE3",
            file_format="pdb",
            source_artifact_id="structure",
        ),
        chains=[ChainSequence(chain_id="A", sequence="K")],
        residues=[
            StructureResidue(
                identity=ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A"),
                atom_count=1,
            )
        ],
    )


def test_complete_report_validates_summary_counts_and_artifact_manifest() -> None:
    selected = candidate_mapping("A")
    report = CompletePocketReport(
        job=AnalysisJob(
            job_id="job1",
            target_name="GSK3B",
            structure_file=artifact("6ae3.pdb", "pdb", artifact_id="structure"),
            paper_files=[artifact("paper.pdf", "pdf", artifact_id="paper1")],
            created_at=datetime.now(),
        ),
        summary=ReportSummary(
            extracted_residue_count=1,
            retained_target_residue_count=1,
            rejected_residue_count=0,
            mapped_residue_count=1,
            ambiguous_residue_count=0,
            unmatched_residue_count=0,
            fpocket_candidate_count=0,
            merged_pocket_count=0,
            selected_pocket_count=0,
            generated_file_count=0,
        ),
        structure=structure_summary(),
        paper_relevance=[],
        literature_refinement=[
            LiteratureRefinementResult(
                article_id="paper1",
                requested_target="GSK3B",
                accepted_mentions=[mention()],
            )
        ],
        mapping_result=MappingResult(
            residue_mappings=[
                ResolvedResidueMapping(
                    source_mention=mention(),
                    candidates=[selected],
                    selected_candidate=selected,
                )
            ]
        ),
        fpocket_result=FpocketRunResult(
            command=["fpocket", "-f", "6ae3.pdb"],
            return_code=0,
            output_directory=artifact("6ae3_out", "directory", artifact_id="fpocket_out"),
        ),
    )

    assert report.summary.mapped_residue_count == 1


def test_complete_report_rejects_inconsistent_summary_counts() -> None:
    with pytest.raises(ValidationError):
        CompletePocketReport(
            job=AnalysisJob(
                job_id="job1",
                target_name="GSK3B",
                structure_file=artifact("6ae3.pdb", "pdb", artifact_id="structure"),
                paper_files=[artifact("paper.pdf", "pdf", artifact_id="paper1")],
                created_at=datetime.now(),
            ),
            summary=ReportSummary(
                extracted_residue_count=99,
                retained_target_residue_count=1,
                rejected_residue_count=0,
                mapped_residue_count=0,
                ambiguous_residue_count=0,
                unmatched_residue_count=0,
                fpocket_candidate_count=0,
                merged_pocket_count=0,
                selected_pocket_count=0,
                generated_file_count=0,
            ),
            structure=structure_summary(),
            paper_relevance=[],
            literature_refinement=[
                LiteratureRefinementResult(
                    article_id="paper1",
                    requested_target="GSK3B",
                    accepted_mentions=[mention()],
                )
            ],
            mapping_result=MappingResult(),
            fpocket_result=FpocketRunResult(
                command=["fpocket", "-f", "6ae3.pdb"],
                return_code=0,
                output_directory=artifact("6ae3_out", "directory", artifact_id="fpocket_out"),
            ),
        )


def test_complete_report_requires_source_artifact_resolution() -> None:
    with pytest.raises(ValidationError):
        CompletePocketReport(
            job=AnalysisJob(
                job_id="job1",
                target_name="GSK3B",
                structure_file=artifact("6ae3.pdb", "pdb", artifact_id="different"),
                paper_files=[artifact("paper.pdf", "pdf", artifact_id="paper1")],
                created_at=datetime.now(),
            ),
            summary=ReportSummary(
                extracted_residue_count=0,
                retained_target_residue_count=0,
                rejected_residue_count=0,
                mapped_residue_count=0,
                ambiguous_residue_count=0,
                unmatched_residue_count=0,
                fpocket_candidate_count=0,
                merged_pocket_count=0,
                selected_pocket_count=0,
                generated_file_count=0,
            ),
            structure=structure_summary(),
            paper_relevance=[],
            literature_refinement=[],
            mapping_result=MappingResult(),
            fpocket_result=FpocketRunResult(
                command=["fpocket", "-f", "6ae3.pdb"],
                return_code=0,
                output_directory=artifact("6ae3_out", "directory", artifact_id="fpocket_out"),
            ),
        )
