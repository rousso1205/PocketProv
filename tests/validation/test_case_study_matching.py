from __future__ import annotations

import csv
import json
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_consolidation import UniqueResidueEvidence
from pocket_platform.validation.case_study_evidence import CaseStudyEvidenceRecord
from pocket_platform.validation.case_study_fpocket import (
    PocketResidueExport,
    PublicationFpocketCandidate,
)
from pocket_platform.validation.case_study_mapping import (
    CandidateMappingExport,
    PublicationResidueMapping,
)
from pocket_platform.validation.case_study_matching import (
    run_case_study_evidence_geometry_matching,
)


def test_exact_overlap_metrics_are_exported(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_mapping(
        tmp_path,
        [
            _mapping("gsk3b-8vme:LYS85", "LYS", 85, "A"),
            _mapping("gsk3b-8vme:ASP133", "ASP", 133, "A"),
        ],
    )
    _write_fpocket(
        tmp_path,
        [
            _candidate(
                "pocket1",
                [_pocket_residue("A", "LYS", 85), _pocket_residue("A", "ASP", 133)],
            ),
        ],
    )

    result = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    metric = result.metrics[0]
    assert metric.recall == 1.0
    assert metric.precision == 1.0
    assert metric.jaccard == 1.0
    assert metric.f1 == 1.0
    assert metric.accepted is True
    assert metric.rejection_reason is None


def test_no_overlap_preserves_rejection_reason(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_mapping(tmp_path, [_mapping("gsk3b-8vme:LYS85", "LYS", 85, "A")])
    _write_fpocket(tmp_path, [_candidate("pocket1", [_pocket_residue("A", "ASP", 133)])])

    result = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    metric = result.metrics[0]
    assert metric.recall == 0.0
    assert metric.precision == 0.0
    assert metric.jaccard == 0.0
    assert metric.f1 is None
    assert metric.rejection_reason == "no_matching_literature_residues"


def test_partial_overlap_recall_precision_jaccard_and_f1(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_mapping(
        tmp_path,
        [
            _mapping("gsk3b-8vme:LYS85", "LYS", 85, "A"),
            _mapping("gsk3b-8vme:ASP133", "ASP", 133, "A"),
        ],
    )
    _write_fpocket(
        tmp_path,
        [
            _candidate(
                "pocket1",
                [
                    _pocket_residue("A", "LYS", 85),
                    _pocket_residue("A", "VAL", 135),
                ],
            )
        ],
    )

    metric = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    ).metrics[0]

    assert metric.recall == 0.5
    assert metric.precision == 0.5
    assert metric.jaccard == 1 / 3
    assert metric.f1 == 0.5
    assert metric.rankable is True
    assert metric.accepted is False
    assert metric.rejection_reason == "jaccard_below_threshold"


def test_chain_and_insertion_code_sensitive_matching(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_mapping(
        tmp_path,
        [
            _mapping("gsk3b-8vme:ASP133", "ASP", 133, "A", insertion_code="A"),
        ],
    )
    _write_fpocket(
        tmp_path,
        [
            _candidate("pocket1", [_pocket_residue("B", "ASP", 133, "A")]),
            _candidate("pocket2", [_pocket_residue("A", "ASP", 133, None)]),
            _candidate("pocket3", [_pocket_residue("A", "ASP", 133, "A")]),
        ],
    )

    result = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert [metric.matched_residue_count for metric in result.metrics] == [0, 0, 1]


def test_unmapped_and_ambiguous_residues_are_excluded_from_denominator(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_mapping(
        tmp_path,
        [
            _mapping("gsk3b-8vme:LYS85", "LYS", 85, "A"),
            _mapping("gsk3b-8vme:ASP133", "ASP", 133, "A", status="ambiguous"),
            _mapping("gsk3b-8vme:ARG141", "ARG", 141, "A", status="unmapped"),
        ],
    )
    _write_fpocket(tmp_path, [_candidate("pocket1", [_pocket_residue("A", "LYS", 85)])])

    result = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.metrics[0].mapped_literature_residue_count == 1
    assert result.metrics[0].recall == 1.0
    assert result.summary.evidence_unavailable_for_overlap_count == 2


def test_ambiguous_candidate_chain_mappings_are_evaluated_without_resolution(
    tmp_path: Path,
) -> None:
    config_path = _write_case(tmp_path)
    ambiguous = _mapping(
        "gsk3b-8vme:ARG96",
        "ARG",
        96,
        "A",
        status="ambiguous",
    ).model_copy(
        update={
            "candidate_mappings": [
                CandidateMappingExport(
                    chain_id="A",
                    residue_name="ARG",
                    residue_number=96,
                    normalized_label="ARG96",
                    method="direct_numbering_fallback",
                    confidence=0.8,
                ),
                CandidateMappingExport(
                    chain_id="B",
                    residue_name="ARG",
                    residue_number=96,
                    normalized_label="ARG96",
                    method="direct_numbering_fallback",
                    confidence=0.8,
                ),
            ],
        }
    )
    _write_mapping(tmp_path, [ambiguous])
    _write_fpocket(tmp_path, [_candidate("pocket1", [_pocket_residue("B", "ARG", 96)])])

    result = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    metric = result.metrics[0]
    assert metric.mapped_literature_residue_count == 1
    assert metric.matched_residue_count == 1
    assert metric.matched_literature_residues == ["gsk3b-8vme:ARG96"]
    assert metric.recall == 1.0
    assert result.summary.evidence_unavailable_for_overlap_count == 0
    assert result.summary.warnings == [
        "ambiguous_equivalent_chain_mappings_evaluated_without_resolution",
        "overlap_metrics_count_unique_literature_residue_identities",
    ]


def test_zero_denominator_metrics_are_null_with_reasons(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_mapping(tmp_path, [_mapping("gsk3b-8vme:LYS85", "LYS", 85, "A", status="unmapped")])
    _write_fpocket(tmp_path, [_candidate("pocket1", [_pocket_residue("A", "LYS", 85)])])

    metric = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    ).metrics[0]

    assert metric.recall is None
    assert metric.metric_unavailable_reasons["recall"] == "no_mapped_literature_residues"
    assert metric.rejection_reason == "zero_literature_residue_denominator"


def test_evidence_subgroup_recalls_and_article_convergence(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_mapping(
        tmp_path,
        [
            _mapping(
                "gsk3b-8vme:LYS85",
                "LYS",
                85,
                "A",
                evidence_types=["ligand_or_substrate_contact", "mutagenesis"],
                supporting_article_ids=["paper-a", "paper-b"],
                support_category="primary_experimental",
                mutagenesis=True,
                ligand_contact=True,
            ),
            _mapping(
                "gsk3b-8vme:ASP133",
                "ASP",
                133,
                "A",
                evidence_types=["crystallographic_structural"],
                supporting_article_ids=["paper-a"],
                crystallographic=True,
                ligand_contact=False,
            ),
        ],
    )
    _write_fpocket(tmp_path, [_candidate("pocket1", [_pocket_residue("A", "LYS", 85)])])

    metric = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    ).metrics[0]

    assert metric.evidence_subgroups["primary_experimental"].recall == 0.5
    assert metric.evidence_subgroups["mutagenesis"].recall == 1.0
    assert metric.evidence_subgroups["ligand_contact"].recall == 1.0
    assert metric.evidence_subgroups["crystallographic"].recall == 0.0
    assert metric.evidence_subgroups["multi_article_ge2"].recall == 1.0
    assert metric.matched_article_ids == ["paper-a", "paper-b"]
    assert metric.matched_article_count == 2
    assert metric.matched_article_fraction == 1.0


def test_repeated_mentions_in_one_article_do_not_inflate_article_count(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_mapping(
        tmp_path,
        [
            _mapping(
                "gsk3b-8vme:LYS85",
                "LYS",
                85,
                "A",
                supporting_article_ids=["paper-a", "paper-a"],
                total_mentions=2,
            )
        ],
    )
    _write_fpocket(tmp_path, [_candidate("pocket1", [_pocket_residue("A", "LYS", 85)])])

    metric = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    ).metrics[0]

    assert metric.matched_article_ids == ["paper-a"]
    assert metric.matched_article_count == 1


def test_outputs_are_deterministic_and_reconcile(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_mapping(
        tmp_path,
        [
            _mapping("gsk3b-8vme:ASP133", "ASP", 133, "A"),
            _mapping("gsk3b-8vme:LYS85", "LYS", 85, "A"),
        ],
    )
    _write_fpocket(
        tmp_path,
        [
            _candidate("pocket2", [_pocket_residue("A", "ASP", 133)]),
            _candidate("pocket1", [_pocket_residue("A", "LYS", 85)]),
        ],
    )

    result = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert [metric.pocket_id for metric in result.metrics] == ["pocket1", "pocket2"]
    assert result.summary.total_fpocket_candidates == 2
    assert result.summary.rankable_candidates == 2
    matched_rows = list(
        csv.DictReader(
            (tmp_path / "case" / "matching" / "matched_residues.csv")
            .read_text(encoding="utf-8")
            .splitlines()
        )
    )
    assert [(row["pocket_id"], row["unique_residue_id"]) for row in matched_rows] == [
        ("pocket1", "gsk3b-8vme:LYS85"),
        ("pocket2", "gsk3b-8vme:ASP133"),
    ]


def test_relative_paths_only_and_no_ligand_reference_consulted(tmp_path: Path) -> None:
    frozen_summary = Path("data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_summary.md")
    before = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    config_path = _write_case(tmp_path)
    _write_mapping(tmp_path, [_mapping("gsk3b-8vme:LYS85", "LYS", 85, "A")])
    _write_fpocket(tmp_path, [_candidate("pocket1", [_pocket_residue("A", "LYS", 85)])])
    validation = tmp_path / "case" / "validation"
    validation.mkdir()
    (validation / "validation_reference.json").write_text(
        json.dumps({"known_ligand_resnames": ["LIG"]}),
        encoding="utf-8",
    )

    run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    output = (tmp_path / "case" / "matching" / "evidence_geometry_metrics.json").read_text(
        encoding="utf-8"
    )
    assert str(tmp_path).replace("\\", "/") not in output.replace("\\", "/")
    assert "known_ligand_resnames" not in output
    after = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    assert after == before


def test_scientific_isolation_keeps_fpocket_geometry_fixed(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_fpocket(tmp_path, [_candidate("pocket1", [_pocket_residue("A", "LYS", 85)])])
    fpocket_path = tmp_path / "case" / "fpocket" / "fpocket_candidates.json"
    before = fpocket_path.read_text(encoding="utf-8")
    _write_mapping(tmp_path, [_mapping("gsk3b-8vme:LYS85", "LYS", 85, "A")])
    first = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )
    _write_mapping(tmp_path, [_mapping("gsk3b-8vme:ASP133", "ASP", 133, "A")])
    second = run_case_study_evidence_geometry_matching(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
        overwrite=True,
    )

    assert first.metrics[0].matched_residue_count == 1
    assert second.metrics[0].matched_residue_count == 0
    assert fpocket_path.read_text(encoding="utf-8") == before


def _write_case(tmp_path: Path) -> Path:
    case_root = tmp_path / "case"
    case_root.mkdir()
    config = gsk3b_8vme_case_study_config().model_copy(
        update={"case_study_root": "case", "structure_path": "input/8VME.pdb"}
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    return config_path


def _write_mapping(tmp_path: Path, mappings: list[PublicationResidueMapping]) -> None:
    mapping_root = tmp_path / "case" / "mapping"
    mapping_root.mkdir(exist_ok=True)
    (mapping_root / "residue_mapping.json").write_text(
        json.dumps(
            {"mappings": [mapping.model_dump(mode="json") for mapping in mappings]},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_fpocket(tmp_path: Path, candidates: list[PublicationFpocketCandidate]) -> None:
    fpocket_root = tmp_path / "case" / "fpocket"
    fpocket_root.mkdir(exist_ok=True)
    (fpocket_root / "fpocket_candidates.json").write_text(
        json.dumps(
            {"candidates": [candidate.model_dump(mode="json") for candidate in candidates]},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    rows = [
        {
            "pocket_id": candidate.pocket_id,
            "chain": residue.chain_id or "",
            "residue_name": residue.residue_name,
            "residue_number": residue.residue_number,
            "insertion_code": residue.insertion_code or "",
            "normalized_structure_residue_identifier": (
                residue.normalized_structure_residue_identifier
            ),
        }
        for candidate in candidates
        for residue in candidate.pocket_residues
    ]
    with (fpocket_root / "pocket_residues.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "pocket_id",
                "chain",
                "residue_name",
                "residue_number",
                "insertion_code",
                "normalized_structure_residue_identifier",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def _mapping(
    unique_id: str,
    residue_name: str,
    residue_number: int,
    chain: str,
    *,
    insertion_code: str | None = None,
    status: str = "mapped",
    evidence_types: list[str] | None = None,
    supporting_article_ids: list[str] | None = None,
    support_category: str = "primary_experimental",
    crystallographic: bool = False,
    mutagenesis: bool = False,
    ligand_contact: bool = True,
    total_mentions: int = 1,
) -> PublicationResidueMapping:
    article_ids = sorted(set(supporting_article_ids or ["paper-a"]))
    evidence = _unique(
        unique_id,
        residue_name,
        residue_number,
        evidence_types=evidence_types or ["ligand_or_substrate_contact"],
        supporting_article_ids=article_ids,
        support_category=support_category,
        crystallographic=crystallographic,
        mutagenesis=mutagenesis,
        ligand_contact=ligand_contact,
        total_mentions=total_mentions,
    )
    updates: dict[str, object] = {
        "mapping_status": status,
        "mapping_warnings": [] if status == "mapped" else [status],
    }
    if status == "mapped":
        updates.update(
            {
                "mapped_chain": chain,
                "mapped_pdb_residue_name": residue_name,
                "mapped_pdb_residue_number": residue_number,
                "insertion_code": insertion_code,
                "mapped_normalized_label": f"{residue_name}{residue_number}{insertion_code or ''}",
                "residue_identity_agreement": True,
                "mapping_method": "fixture_exact",
                "mapping_confidence": 1.0,
            }
        )
    return PublicationResidueMapping(
        unique_residue_id=unique_id,
        literature_residue_name=residue_name,
        literature_residue_number=residue_number,
        normalized_literature_label=f"{residue_name}{residue_number}",
        supporting_article_count=len(article_ids),
        support_category=support_category,
        source_unique_residue=evidence,
        mapping_status="unmapped",
    ).model_copy(update=updates)


def _unique(
    unique_id: str,
    residue_name: str,
    residue_number: int,
    *,
    evidence_types: list[str],
    supporting_article_ids: list[str],
    support_category: str,
    crystallographic: bool,
    mutagenesis: bool,
    ligand_contact: bool,
    total_mentions: int,
) -> UniqueResidueEvidence:
    records = [
        CaseStudyEvidenceRecord(
            evidence_id=f"{unique_id}:evidence:{index}",
            article_id=article_id,
            source_filename=f"{article_id}.pdf",
            article_title="Fixture paper",
            section_title="Results",
            source_text=f"{residue_name}{residue_number} supports binding.",
            residue_raw=f"{residue_name}{residue_number}",
            residue_name=residue_name,
            residue_number=residue_number,
            target_name="Glycogen synthase kinase-3 beta",
            target_attribution_status="target_attributed",
            target_attributed=True,
            evidence_type=evidence_types[0],
            confidence=0.9,
            status="accepted",
        )
        for index, article_id in enumerate(supporting_article_ids[:total_mentions] or ["paper-a"])
    ]
    return UniqueResidueEvidence(
        unique_residue_id=unique_id,
        target_id="gsk3b-8vme",
        residue_name=residue_name,
        residue_number=residue_number,
        normalized_label=f"{residue_name}{residue_number}",
        total_mentions=total_mentions,
        supporting_article_count=len(set(supporting_article_ids)),
        supporting_article_ids=sorted(set(supporting_article_ids)),
        evidence_record_ids=[record.evidence_id for record in records],
        evidence_records=records,
        evidence_types=sorted(set(evidence_types)),
        experimental_methods=["fixture"],
        support_category=support_category,  # type: ignore[arg-type]
        crystallographic_support=crystallographic,
        ligand_or_substrate_contact_support=ligand_contact,
        catalytic_or_functional_support="catalytic_or_functional" in evidence_types,
        mutagenesis_support=mutagenesis,
        regulatory_or_allosteric_support=False,
        review_support=False,
        computational_support=False,
        source_sections=["Results"],
        explicitly_reported_chains=[],
    )


def _candidate(
    pocket_id: str,
    residues: list[PocketResidueExport],
    *,
    rank: int | None = None,
) -> PublicationFpocketCandidate:
    native_rank = rank
    if native_rank is None:
        native_rank = int(pocket_id.removeprefix("pocket"))
    return PublicationFpocketCandidate(
        pocket_id=pocket_id,
        native_fpocket_rank=native_rank,
        fpocket_score=float(native_rank),
        druggability_score=0.5,
        volume=100.0,
        alpha_sphere_count=2,
        pocket_residue_count=len(residues),
        pocket_residues=residues,
        centroid_source="unavailable",
    )


def _pocket_residue(
    chain: str,
    residue_name: str,
    residue_number: int,
    insertion_code: str | None = None,
) -> PocketResidueExport:
    return PocketResidueExport(
        chain_id=chain,
        residue_name=residue_name,
        residue_number=residue_number,
        insertion_code=insertion_code,
        normalized_structure_residue_identifier=(
            f"{chain}:{residue_name}:{residue_number}{insertion_code or ''}"
        ),
    )
