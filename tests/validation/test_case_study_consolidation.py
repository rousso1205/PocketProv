from __future__ import annotations

import csv
import json
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_consolidation import (
    run_case_study_evidence_consolidation,
)
from pocket_platform.validation.case_study_evidence import CaseStudyEvidenceRecord


def test_same_residue_twice_in_one_article_consolidates_to_one_unique_residue(
    tmp_path: Path,
) -> None:
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record("ev-001", "article-a", "Arg96", "ARG", 96),
            _record("ev-002", "article-a", "Arg96", "ARG", 96),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert len(result.unique_residues) == 1
    residue = result.unique_residues[0]
    assert residue.normalized_label == "ARG96"
    assert residue.total_mentions == 2
    assert residue.supporting_article_count == 1
    assert residue.supporting_article_ids == ["article-a"]
    assert residue.evidence_record_ids == ["ev-001", "ev-002"]


def test_same_residue_from_three_articles_tracks_independent_article_support(
    tmp_path: Path,
) -> None:
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record("ev-001", "article-a", "Arg96", "ARG", 96),
            _record("ev-002", "article-b", "Arg96", "ARG", 96),
            _record("ev-003", "article-c", "Arg96", "ARG", 96),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    residue = result.unique_residues[0]
    assert residue.supporting_article_count == 3
    assert residue.supporting_article_ids == ["article-a", "article-b", "article-c"]
    assert result.summary.residues_supported_by_at_least_3_independent_articles == 1


def test_mixed_experimental_and_review_support_is_classified_as_mixed(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record(
                "ev-001",
                "article-a",
                "Arg96",
                "ARG",
                96,
                evidence_type="crystallographic_structural",
                method="X-ray crystallography",
            ),
            _record(
                "ev-002",
                "article-b",
                "Arg96",
                "ARG",
                96,
                evidence_type="review_or_background",
                method=None,
            ),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    residue = result.unique_residues[0]
    assert residue.support_category == "mixed"
    assert residue.crystallographic_support is True
    assert residue.review_support is True
    assert residue.experimental_methods == ["X-ray crystallography"]


def test_computational_only_and_review_only_remain_identifiable(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record(
                "ev-001",
                "article-a",
                "Phe93",
                "PHE",
                93,
                evidence_type="computational_only",
                method="computational modeling",
            ),
            _record(
                "ev-002",
                "article-b",
                "Phe67",
                "PHE",
                67,
                evidence_type="review_or_background",
                method=None,
            ),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    by_label = {item.normalized_label: item for item in result.unique_residues}
    assert by_label["PHE93"].support_category == "computational_only"
    assert by_label["PHE93"].computational_support is True
    assert by_label["PHE67"].support_category == "secondary_review"
    assert by_label["PHE67"].review_support is True
    assert result.summary.residues_supported_only_by_computational_evidence == 1
    assert result.summary.residues_supported_only_by_review_background_evidence == 1


def test_mutagenesis_and_ligand_support_counts_are_retained(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record("ev-001", "article-a", "Lys205", "LYS", 205, evidence_type="mutagenesis"),
            _record(
                "ev-002",
                "article-b",
                "Arg180",
                "ARG",
                180,
                evidence_type="ligand_or_substrate_contact",
            ),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    by_label = {item.normalized_label: item for item in result.unique_residues}
    assert by_label["LYS205"].mutagenesis_support is True
    assert by_label["ARG180"].ligand_or_substrate_contact_support is True
    assert result.summary.residues_with_mutagenesis_support == 1
    assert result.summary.residues_with_ligand_or_substrate_contact_support == 1


def test_unresolved_and_rejected_records_are_exported_separately(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record(
                "ev-001",
                "article-a",
                "AspXX",
                None,
                None,
                status="uncertain",
                target_attributed=False,
                warnings=["residue_normalization_failed"],
            ),
            _record(
                "ev-002",
                "article-a",
                "Lys33",
                "LYS",
                33,
                status="rejected",
                target_attributed=False,
                warnings=["comparison_protein_residue"],
            ),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.unique_residues == []
    assert [item.evidence_id for item in result.unresolved_records] == ["ev-001", "ev-002"]
    assert result.unresolved_records[0].unresolved_reason == "record_status_uncertain"
    assert result.unresolved_records[1].unresolved_reason == "record_status_rejected"


def test_mapping_ineligible_non_target_records_are_not_consolidated(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record(
                "ev-001",
                "article-a",
                "Ser45",
                "SER",
                45,
                residue_owner="substrate_or_peptide",
                target_attributed=False,
                status="accepted",
            ),
            _record("ev-002", "article-a", "Arg96", "ARG", 96),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert [item.normalized_label for item in result.unique_residues] == ["ARG96"]
    assert result.unresolved_records[0].unresolved_reason == (
        "mapping_ineligible_substrate_or_peptide"
    )


def test_conflicting_residue_identities_are_flagged(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record("ev-001", "article-a", "Arg96", "ARG", 96),
            _record("ev-002", "article-b", "Lys96", "LYS", 96),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert len(result.unique_residues) == 2
    assert all(
        item.conflicts == ["same_residue_number_different_names:ARG96,LYS96"]
        for item in result.unique_residues
    )


def test_explicit_literature_chain_is_preserved_but_not_used_for_deduplication(
    tmp_path: Path,
) -> None:
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record("ev-001", "article-a", "A:Arg96", "ARG", 96, chain_id="A"),
            _record("ev-002", "article-b", "B:Arg96", "ARG", 96, chain_id="B"),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert len(result.unique_residues) == 1
    residue = result.unique_residues[0]
    assert residue.normalized_label == "ARG96"
    assert residue.explicitly_reported_chains == ["A", "B"]
    assert residue.conflicts == ["multiple_explicit_literature_chains"]


def test_deterministic_order_summary_reconciliation_and_no_absolute_paths(
    tmp_path: Path,
) -> None:
    frozen_summary = Path(
        "data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_summary.md"
    )
    before = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    config_path = _write_case_config(tmp_path)
    _write_raw_records(
        tmp_path,
        [
            _record("ev-003", "article-c", "Arg180", "ARG", 180),
            _record("ev-001", "article-a", "Arg96", "ARG", 96),
            _record("ev-002", "article-b", "Arg96", "ARG", 96),
        ],
    )

    result = run_case_study_evidence_consolidation(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert [item.normalized_label for item in result.unique_residues] == ["ARG96", "ARG180"]
    assert result.summary.total_raw_evidence_records == 3
    assert result.summary.total_residue_mentions == 3
    assert result.summary.normalized_residue_mentions == 3
    assert result.summary.unique_normalized_residue_positions == 2
    json_text = (
        tmp_path / "case" / "evidence" / "unique_residue_evidence.json"
    ).read_text(encoding="utf-8")
    assert str(tmp_path).replace("\\", "/") not in json_text.replace("\\", "/")
    csv_rows = list(
        csv.DictReader(
            (tmp_path / "case" / "evidence" / "unique_residue_evidence.csv")
            .read_text(encoding="utf-8")
            .splitlines()
        )
    )
    assert [row["normalized_label"] for row in csv_rows] == ["ARG96", "ARG180"]
    after = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    assert after == before


def _write_case_config(tmp_path: Path) -> Path:
    case_root = tmp_path / "case"
    case_root.mkdir(parents=True)
    config = gsk3b_8vme_case_study_config().model_copy(
        update={
            "case_study_root": "case",
            "literature_pdf_paths": ["input/paper_a.pdf"],
            "literature_files": ["input/paper_a.pdf"],
        }
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    return config_path


def _write_raw_records(tmp_path: Path, records: list[CaseStudyEvidenceRecord]) -> None:
    evidence_root = tmp_path / "case" / "evidence"
    evidence_root.mkdir(parents=True, exist_ok=True)
    (evidence_root / "literature_evidence.json").write_text(
        json.dumps(
            {"records": [record.model_dump(mode="json") for record in records]},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _record(
    evidence_id: str,
    article_id: str,
    raw: str,
    residue_name: str | None,
    residue_number: int | None,
    *,
    evidence_type: str = "ligand_or_substrate_contact",
    method: str | None = "X-ray crystallography",
    status: str = "accepted",
    target_attributed: bool = True,
    residue_owner: str = "target_protein",
    chain_id: str | None = None,
    warnings: list[str] | None = None,
) -> CaseStudyEvidenceRecord:
    return CaseStudyEvidenceRecord(
        evidence_id=evidence_id,
        article_id=article_id,
        source_filename=f"{article_id}.pdf",
        article_title=f"Fixture {article_id}",
        section_title="Results",
        source_text=f"GSK3B {raw} is reported in the binding site.",
        residue_raw=raw,
        residue_name=residue_name,
        residue_number=residue_number,
        target_name="Glycogen synthase kinase-3 beta",
        target_attribution_status=(
            "target_attributed" if target_attributed else "ambiguous_target"
        ),
        target_attributed=target_attributed,
        residue_owner=residue_owner,  # type: ignore[arg-type]
        residue_owner_confidence=0.9 if target_attributed else 0.0,
        residue_owner_reason="fixture",
        target_mapping_eligible=target_attributed and residue_owner == "target_protein",
        chain_id=chain_id,
        evidence_type=evidence_type,  # type: ignore[arg-type]
        experimental_method=method,
        confidence=0.9 if target_attributed else 0.0,
        status=status,  # type: ignore[arg-type]
        warnings=warnings or [],
    )
