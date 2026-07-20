import json
from pathlib import Path

from pocket_platform.config import AppSettings, FileInputSettings, PocketMergingSettings
from pocket_platform.schemas.common import (
    AtomCoordinate,
    EvidenceSpan,
    FileArtifact,
    ResidueIdentity,
)
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate, FpocketDescriptorSet
from pocket_platform.schemas.literature import ExtractedLiteraturePocket, ExtractedResidueMention
from pocket_platform.schemas.mapping import InterfacePocketMapping
from pocket_platform.schemas.matching import (
    PocketMatchMetrics,
    PocketMatchResult,
    ResiduePocketContact,
)
from scripts.run_gsk3b_stage5_merging_ranking import run_stage5_gsk3b_merging_ranking


def test_stage5_merges_fragments_normalizes_and_ranks_merged_top(tmp_path: Path) -> None:
    inputs = write_stage4_inputs(tmp_path / "stage4")
    report_dir = tmp_path / "stage5"

    result = run_stage5_gsk3b_merging_ranking(
        fpocket_candidates_path=inputs["candidates"],
        pocket_match_results_path=inputs["matches"],
        unique_residue_consolidation_path=inputs["consolidation"],
        report_directory=report_dir,
        settings=settings(tmp_path),
    )

    metrics = json.loads((report_dir / "stage5_metrics.json").read_text(encoding="utf-8"))
    ranking = json.loads((report_dir / "ranking.json").read_text(encoding="utf-8"))
    merged = json.loads((report_dir / "merged_pockets.json").read_text(encoding="utf-8"))
    normalization = json.loads(
        (report_dir / "descriptor_normalization.json").read_text(encoding="utf-8")
    )
    summary = (report_dir / "stage5_summary.md").read_text(encoding="utf-8")

    assert result.stage_passed is True
    assert metrics["input_candidate_count"] == 3
    assert metrics["eligible_merge_edge_count"] == 1
    assert metrics["rejected_merge_edge_count"] == 2
    assert metrics["merged_rankable_count"] == 1
    assert metrics["unmerged_rankable_count"] == 3
    assert metrics["top_ranked_result_ids"] == ["merged_pocket1_pocket2"]
    assert metrics["top_primary_benchmark_recall"] == 1.0
    assert metrics["score_label"] == "score_not_probability"
    assert ranking[0]["result_id"] == "merged_pocket1_pocket2"
    assert ranking[0]["score_label"] == "score_not_probability"
    assert ranking[0]["pocket_kind"] == "merged"
    assert merged[0]["merged_pocket"]["metrics"]["literature_recall"] == 1.0
    assert any(record["raw_value"] == 0.0 for record in normalization["records"])
    assert "score_not_probability" in summary
    assert str(tmp_path) not in summary


def test_stage5_equal_recall_alone_does_not_trigger_merge(tmp_path: Path) -> None:
    inputs = write_stage4_inputs(tmp_path / "stage4", far_fragments=True)
    report_dir = tmp_path / "stage5"

    result = run_stage5_gsk3b_merging_ranking(
        fpocket_candidates_path=inputs["candidates"],
        pocket_match_results_path=inputs["matches"],
        unique_residue_consolidation_path=inputs["consolidation"],
        report_directory=report_dir,
        settings=settings(tmp_path),
    )

    decisions = json.loads((report_dir / "merge_decisions.json").read_text(encoding="utf-8"))
    metrics = json.loads((report_dir / "stage5_metrics.json").read_text(encoding="utf-8"))

    assert result.stage_passed is False
    assert decisions["eligible"] == []
    assert any(
        item["rejection_reason"] == "alpha_sphere_separation_above_threshold"
        for item in decisions["rejected"]
    )
    assert metrics["failed_checks"] == ["top_primary_benchmark_recall_below_0.75"]


def test_stage5_missing_descriptors_remain_missing_without_positive_defaults(
    tmp_path: Path,
) -> None:
    inputs = write_stage4_inputs(tmp_path / "stage4", missing_descriptors=True)
    report_dir = tmp_path / "stage5"

    run_stage5_gsk3b_merging_ranking(
        fpocket_candidates_path=inputs["candidates"],
        pocket_match_results_path=inputs["matches"],
        unique_residue_consolidation_path=inputs["consolidation"],
        report_directory=report_dir,
        settings=settings(tmp_path),
    )

    normalization = json.loads(
        (report_dir / "descriptor_normalization.json").read_text(encoding="utf-8")
    )
    ranking = json.loads((report_dir / "ranking.json").read_text(encoding="utf-8"))

    missing_records = [
        record for record in normalization["records"] if record["normalized_value"] is None
    ]
    assert missing_records
    assert all(record["exclusion_reason"] for record in missing_records)
    assert any("fpocket_score" in item["missing_components"] for item in ranking)


def write_stage4_inputs(
    directory: Path,
    *,
    far_fragments: bool = False,
    missing_descriptors: bool = False,
) -> dict[str, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    p1 = candidate("pocket1", x=0.0, score=0.0, druggability=0.8, residues=primary_residues()[:4])
    p2_x = 30.0 if far_fragments else 2.0
    p2 = candidate(
        "pocket2",
        x=p2_x,
        score=None if missing_descriptors else 2.0,
        druggability=None if missing_descriptors else 0.9,
        residues=primary_residues()[4:],
    )
    p3 = candidate("pocket3", x=80.0, score=1.0, druggability=0.1, residues=[residue("SER", 261)])
    candidates = [p1, p2, p3]
    metrics = [
        candidate_metric("pocket1", primary_residues()[:4], score=0.5),
        candidate_metric("pocket2", primary_residues()[4:], score=0.5),
        candidate_metric("pocket3", [], score=0.0),
    ]
    matches = [
        match_result(p1, primary_residues()[:4], matched_count=4),
        match_result(p2, primary_residues()[4:], matched_count=4),
        match_result(p3, [], matched_count=0),
    ]
    candidates_path = directory / "fpocket_candidates.json"
    matches_path = directory / "pocket_match_results.json"
    consolidation_path = directory / "unique_residue_consolidation.json"
    candidates_path.write_text(
        json.dumps({"candidates": [item.model_dump(mode="json") for item in candidates]}),
        encoding="utf-8",
    )
    matches_path.write_text(
        json.dumps(
            {
                "candidate_metrics": metrics,
                "locked_match_results": [item.model_dump(mode="json") for item in matches],
            }
        ),
        encoding="utf-8",
    )
    consolidation_path.write_text(
        json.dumps([{"residue_key": item} for item in primary_labels()]),
        encoding="utf-8",
    )
    return {
        "candidates": candidates_path,
        "matches": matches_path,
        "consolidation": consolidation_path,
    }


def candidate_metric(
    candidate_id: str,
    matched: list[ResidueIdentity],
    *,
    score: float,
) -> dict[str, object]:
    labels = [label(item) for item in matched]
    return {
        "candidate_id": candidate_id,
        "literature_mention_recall": score,
        "unique_literature_residue_recall": score,
        "primary_benchmark_recall": score,
        "candidate_residue_precision": 1.0 if matched else 0.0,
        "jaccard_similarity": score,
        "mapping_quality": 1.0,
        "evidence_completeness": 1.0,
        "matched_mention_ids": [f"m-{item}" for item in labels],
        "matched_unique_residue_identities": labels,
        "matched_primary_benchmark_residues": labels,
        "matched_chains": ["A"] if matched else [],
        "accepted_by_locked_matcher": bool(matched),
        "rejection_reason": None if matched else "no_residue_contacts",
    }


def match_result(
    fpocket_candidate: FpocketCandidate,
    matched: list[ResidueIdentity],
    *,
    matched_count: int,
) -> PocketMatchResult:
    denominator = primary_labels()
    metrics = PocketMatchMetrics(
        literature_recall=matched_count / len(denominator),
        candidate_precision=1.0 if matched else 0.0,
        jaccard_similarity=matched_count / len(denominator),
        mean_residue_to_pocket_distance_angstrom=0.0 if matched else None,
        ranking_score=None,
        literature_residue_denominator=len(denominator),
        matched_literature_residue_count=matched_count,
        denominator_basis="successfully_mapped_residues",
        denominator_source_ids=[f"m-{item}" for item in denominator],
    )
    return PocketMatchResult(
        match_id=f"lit:{fpocket_candidate.candidate_id}",
        interface_mapping=InterfacePocketMapping(
            literature_pocket=literature_pocket(),
            clusters=[],
            participating_chains=["A"],
            is_resolved=True,
        ),
        fpocket_candidate=fpocket_candidate,
        contacts=[
            ResiduePocketContact(
                residue=item,
                candidate_id=fpocket_candidate.candidate_id,
                contact_fraction=1.0,
                minimum_distance_angstrom=0.0,
            )
            for item in matched
        ],
        metrics=metrics,
    )


def candidate(
    candidate_id: str,
    *,
    x: float,
    score: float | None,
    druggability: float | None,
    residues: list[ResidueIdentity],
) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(
            score=score,
            druggability_score=druggability,
            volume=100.0 + x,
            alpha_sphere_count=1,
            mean_alpha_sphere_radius=1.0,
            descriptor_source_artifact_id="fpocket:info",
        ),
        residues=residues,
        alpha_spheres=[
            AlphaSphere(
                sphere_id=f"{candidate_id}:s1",
                center=AtomCoordinate(x=x, y=0.0, z=0.0),
                radius_angstrom=1.0,
            )
        ],
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
            artifact_type="fpocket_pocket_atoms",
            provenance="test",
        ),
    )


def literature_pocket() -> ExtractedLiteraturePocket:
    mentions = [
        ExtractedResidueMention(
            mention_id=f"m-{label(item)}",
            residue=item,
            source_notation=label(item),
            attributed_target="GSK3B",
            confidence=1.0,
            evidence=EvidenceSpan(text=f"{label(item)} evidence.", source_id="section-1"),
        )
        for item in primary_residues()
    ]
    return ExtractedLiteraturePocket(
        pocket_id="lit",
        name="Literature pocket",
        evidence=[EvidenceSpan(text="Pocket evidence.", source_id="section-1")],
        residue_mentions=mentions,
    )


def primary_residues() -> list[ResidueIdentity]:
    return [
        residue("ASN", 64),
        residue("LYS", 85),
        residue("VAL", 110),
        residue("ASP", 133),
        residue("VAL", 135),
        residue("LEU", 188),
        residue("CYS", 199),
        residue("GLY", 262),
    ]


def primary_labels() -> list[str]:
    return [label(item) for item in primary_residues()]


def residue(name: str, number: int) -> ResidueIdentity:
    return ResidueIdentity(chain_id="A", residue_name=name, residue_number=number)


def label(item: ResidueIdentity) -> str:
    return f"{item.residue_name}{item.residue_number}{item.insertion_code or ''}"


def settings(tmp_path: Path) -> AppSettings:
    return AppSettings(
        file_inputs=FileInputSettings(job_root_directory=tmp_path / "jobs"),
        pocket_merging=PocketMergingSettings(
            maximum_alpha_sphere_separation_angstrom=6.0,
            maximum_merged_expansion_ratio=10.0,
            minimum_residue_overlap=0.0,
            require_same_literature_pocket=True,
        ),
    )
