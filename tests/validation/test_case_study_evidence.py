from __future__ import annotations

import csv
import json
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_evidence import run_case_study_evidence_extraction


def test_extracts_publication_evidence_types_from_cleaned_literature(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {
                "Structural evidence": (
                    "GSK3B X-ray crystal structure shows Arg96 contacts the inhibitor in "
                    "the binding pocket."
                ),
                "Mutagenesis evidence": (
                    "GSK3B mutagenesis of Lys205 reduced ligand binding activity."
                ),
                "Functional evidence": (
                    "GSK3B catalytic residue Tyr216 controls kinase activity at the site."
                ),
                "Review evidence": (
                    "Review background states that GSK3B Phe67 contributes to inhibitor binding."
                ),
                "Computational evidence": (
                    "Computational docking suggested GSK3B Phe93 interacts with the ligand."
                ),
            },
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    by_residue = {record.residue_raw: record for record in result.records}
    assert by_residue["Arg96"].evidence_type == "crystallographic_structural"
    assert by_residue["Arg96"].experimental_method == "X-ray crystallography"
    assert by_residue["Lys205"].evidence_type == "mutagenesis"
    assert by_residue["Lys205"].experimental_method == "mutagenesis"
    assert by_residue["Tyr216"].evidence_type == "catalytic_or_functional"
    assert by_residue["Phe67"].evidence_type == "review_or_background"
    assert by_residue["Phe93"].evidence_type == "computational_only"
    assert all(record.target_attributed for record in result.records)
    assert all(record.status == "accepted" for record in result.records)


def test_same_residue_in_two_papers_remains_two_raw_records(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {"Results": "GSK3B Arg96 forms a ligand contact in the binding pocket."},
        ),
    )
    _write_literature_article(
        tmp_path,
        article_id="article-b",
        filename="paper_b.pdf",
        cleaned_path="literature/cleaned/article-b.cleaned.txt",
        text=_cleaned_text(
            "Article B",
            {"Results": "GSK3B Arg96 was observed near the inhibitor binding site."},
        ),
        append=True,
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    arg96_records = [record for record in result.records if record.residue_raw == "Arg96"]
    assert len(arg96_records) == 2
    assert {record.article_id for record in arg96_records} == {"article-a", "article-b"}
    assert [record.evidence_id for record in arg96_records] == [
        "evidence-0001-0001",
        "evidence-0002-0001",
    ]


def test_malformed_residue_text_is_retained_as_uncertain(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {"Results": "GSK3B AspXX was discussed near the inhibitor binding site."},
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert len(result.records) == 1
    record = result.records[0]
    assert record.residue_raw == "AspXX"
    assert record.residue_name is None
    assert record.residue_number is None
    assert record.status == "uncertain"
    assert record.warnings == ["residue_normalization_failed"]


def test_target_attribution_rejects_comparison_protein_evidence(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {"Results": "CDK2 Lys33 forms a ligand contact, whereas GSK3B binds elsewhere."},
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert len(result.records) == 1
    record = result.records[0]
    assert record.residue_raw == "Lys33"
    assert record.target_attributed is False
    assert record.target_attribution_status == "comparison_protein"
    assert record.status == "rejected"
    assert "comparison_protein_residue" in record.warnings
    assert "residue_owner_comparison_protein" in record.warnings


def test_explicit_gsk3b_residue_is_target_mapping_eligible(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    sentence = "Arg96 of GSK3B forms part of the ATP-binding pocket."
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text("Article A", {"Results": sentence}),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    record = result.records[0]
    assert record.residue_owner == "target_protein"
    assert record.target_mapping_eligible is True
    assert record.target_attributed is True
    assert record.source_text == sentence


def test_peptide_residue_in_gsk3b_sentence_is_not_target_attributed(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    sentence = "GSK3B phosphorylates the peptide residue Ser45 in the substrate."
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text("Article A", {"Results": sentence}),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    record = result.records[0]
    assert record.residue_raw == "Ser45"
    assert record.residue_owner == "substrate_or_peptide"
    assert record.target_attributed is False
    assert record.target_mapping_eligible is False
    assert record.target_attribution_status == "substrate_or_peptide"


def test_residue_of_non_target_acronym_is_not_target_mapping_eligible(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    sentence = "GSK3B only phosphorylates Ser 656 of GS after priming."
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text("Article A", {"Results": sentence}),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    record = result.records[0]
    assert record.residue_raw == "Ser656"
    assert record.residue_owner == "other_protein"
    assert record.target_mapping_eligible is False


def test_ambiguous_ownership_remains_ambiguous(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {"Results": "GSK3B and Ser45 were discussed in relation to phosphorylation."},
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.records[0].residue_owner == "ambiguous"
    assert result.records[0].target_mapping_eligible is False


def test_beta_symbol_variants_normalize_for_target_matching(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {
                "Results": (
                    "GSK-3β residue Arg96 contacts the inhibitor. "
                    "GSK-3Î² residue Lys85 lines the pocket."
                )
            },
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert {record.residue_raw for record in result.records} == {"Arg96", "Lys85"}
    assert all(record.residue_owner == "target_protein" for record in result.records)


def test_ocr_beta_variant_and_mutation_context_is_target_owned(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    sentence = (
        "Arg 96 is one of three positively charged residues in the priming pocket, "
        "where it interacts with the phosphoryl group during substrate recognition, "
        "and the R96A mutation has large detrimental effects on GSK-3\u256c\u2593 "
        "reactions with phosphoprimed substrates."
    )
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text("Article A", {"Results": sentence}),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    record = result.records[0]
    assert record.residue_raw == "Arg96"
    assert record.residue_owner == "target_protein"
    assert record.target_mapping_eligible is True
    assert record.source_text == sentence


def test_residue_normalization_does_not_convert_arbitrary_numbers(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {"Results": "GSK3B was tested with 45 compounds and 96 assay wells."},
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.records == []


def test_non_target_residues_remain_in_attribution_audit(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {"Results": "GSK3B phosphorylates the peptide residue Thr41 in the substrate."},
        ),
    )

    run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    rows = list(
        csv.DictReader(
            (tmp_path / "case" / "evidence" / "residue_attribution_audit.csv")
            .read_text(encoding="utf-8")
            .splitlines()
        )
    )
    assert rows[0]["raw_residue_text"] == "Thr41"
    assert rows[0]["residue_owner"] == "substrate_or_peptide"
    assert rows[0]["target_mapping_eligible"] == "false"


def test_article_qc_counts_include_owner_classes(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {
                "Results": (
                    "Arg96 of GSK3B forms part of the ATP-binding pocket. "
                    "GSK3B phosphorylates peptide residue Ser45."
                )
            },
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    counts = result.summary.article_qc_counts["article-a"]
    assert counts["raw_residue_mentions"] == 2
    assert counts["target_protein_residues"] == 1
    assert counts["substrate_peptide_residues"] == 1
    assert counts["target_mapping_eligible_residues"] == 1


def test_chain_is_not_invented_and_source_span_is_preserved(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    sentence = "GSK3B Arg180 forms a ligand contact in the binding site."
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text("Article A", {"Results": sentence}),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.records[0].chain_id is None
    assert result.records[0].source_text == sentence


def test_summary_counts_and_csv_outputs_match_records(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {
                "Results": (
                    "GSK3B Arg96 contacts the inhibitor in the binding pocket. "
                    "GSK3B AspXX was discussed near the ligand binding site."
                )
            },
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    summary = result.summary
    assert summary.articles_available == 1
    assert summary.articles_processed == 1
    assert summary.articles_with_at_least_one_residue_record == 1
    assert summary.total_residue_mentions == 2
    assert summary.successfully_normalized_residue_mentions == 1
    assert summary.rejected_or_uncertain_residue_mentions == 1
    assert summary.target_attributed_evidence_records == 1

    csv_path = tmp_path / "case" / "evidence" / "literature_evidence.csv"
    rows = list(csv.DictReader(csv_path.read_text(encoding="utf-8").splitlines()))
    assert len(rows) == len(result.records)
    assert rows[0]["evidence_id"] == "evidence-0001-0001"


def test_persisted_outputs_use_relative_paths_and_do_not_touch_frozen_outputs(
    tmp_path: Path,
) -> None:
    frozen_summary = Path(
        "data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_summary.md"
    )
    before = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {"Results": "GSK3B Arg96 forms a ligand contact in the binding pocket."},
        ),
    )

    run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    evidence_json = (tmp_path / "case" / "evidence" / "literature_evidence.json").read_text(
        encoding="utf-8"
    )
    assert str(tmp_path).replace("\\", "/") not in evidence_json.replace("\\", "/")
    after = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    assert after == before


def test_scientific_urls_do_not_trip_absolute_path_guard(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {
                "Results": (
                    "GSK3B Arg96 forms a ligand contact in the binding pocket. "
                    "Supplementary material is referenced at https://example.org/data."
                )
            },
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert len(result.records) == 1
    assert result.records[0].residue_raw == "Arg96"


def test_one_letter_residue_notation_is_normalized_in_target_context(
    tmp_path: Path,
) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {
                "Results": (
                    "GSK3B activity depends on active site residues D93 and D289. "
                    "The GSK3B inhibitor binding flap spans Y128-G138."
                )
            },
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    by_raw = {record.residue_raw: record for record in result.records}
    assert by_raw["D93"].residue_name == "ASP"
    assert by_raw["D93"].residue_number == 93
    assert by_raw["D289"].residue_name == "ASP"
    assert by_raw["Y128"].residue_name == "TYR"
    assert by_raw["G138"].residue_name == "GLY"
    assert all(record.target_mapping_eligible for record in by_raw.values())
    assert all(
        "one_letter_residue_notation_normalized" in record.warnings
        for record in by_raw.values()
    )


def test_one_letter_residue_notation_requires_target_context(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {"Results": "Active site residues D93 and D289 were mentioned."},
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.records == []


def test_one_letter_inhibitor_names_are_not_residue_records(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {
                "Results": (
                    "The BACE1 crystal structure with inhibitor C3 binding was compared "
                    "with the active site."
                )
            },
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert all(record.residue_raw != "C3" for record in result.records)


def test_section_title_can_anchor_target_for_active_site_residues(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Article A",
            {
                "Binding of GSK3B to inhibitor": (
                    "The side chains of Asp32 and Asp228 in the active site are shown."
                )
            },
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    by_raw = {record.residue_raw: record for record in result.records}
    assert by_raw["Asp32"].target_mapping_eligible is True
    assert by_raw["Asp228"].target_mapping_eligible is True


def test_article_title_can_anchor_target_for_active_site_figure_caption(
    tmp_path: Path,
) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "Crystal structure of GSK3B",
            {"2 FIG. 2": "The side chains of Asp32 and Asp228 in the active site are shown."},
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    by_raw = {record.residue_raw: record for record in result.records}
    assert by_raw["Asp32"].target_mapping_eligible is True
    assert by_raw["Asp228"].target_mapping_eligible is True


def test_non_positive_residue_numbers_are_not_mapping_eligible(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path)
    _write_literature_article(
        tmp_path,
        article_id="article-a",
        filename="paper_a.pdf",
        cleaned_path="literature/cleaned/article-a.cleaned.txt",
        text=_cleaned_text(
            "GSK3B inhibitor article",
            {"Results": "GSK3B Val0 was listed near the inhibitor binding site."},
        ),
    )

    result = run_case_study_evidence_extraction(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    record = result.records[0]
    assert record.residue_raw == "Val0"
    assert record.target_mapping_eligible is False
    assert record.status == "rejected"
    assert "non_positive_residue_number_rejected" in record.warnings


def test_case_config_supports_literature_files_alias() -> None:
    config = gsk3b_8vme_case_study_config()

    assert config.literature_files == config.literature_pdf_paths
    assert config.configured_literature_files() == [
        "input/gsk3b_8vme_article1.pdf",
        "input/gsk3b_8vme_article2.pdf",
        "input/gsk3b_8vme_article3.pdf",
        "input/gsk3b_8vme_article4.pdf",
    ]


def _write_case_config(tmp_path: Path) -> Path:
    case_root = tmp_path / "case"
    case_root.mkdir(parents=True)
    config = gsk3b_8vme_case_study_config().model_copy(
        update={
            "case_study_root": "case",
            "literature_pdf_paths": ["input/paper_a.pdf", "input/paper_b.pdf"],
            "literature_files": ["input/paper_a.pdf", "input/paper_b.pdf"],
        }
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    return config_path


def _write_literature_article(
    tmp_path: Path,
    *,
    article_id: str,
    filename: str,
    cleaned_path: str,
    text: str,
    append: bool = False,
) -> None:
    case_root = tmp_path / "case"
    cleaned_file = case_root / cleaned_path
    cleaned_file.parent.mkdir(parents=True, exist_ok=True)
    cleaned_file.write_text(text, encoding="utf-8")
    metadata_path = case_root / "literature" / "literature_articles.json"
    if append:
        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        articles = payload["articles"]
    else:
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        articles = []
    articles.append(
        {
            "article_id": article_id,
            "configured_path": f"input/{filename}",
            "original_filename": filename,
            "title": text.splitlines()[0],
            "authors": ["Fixture Author"],
            "doi": "10.0000/fixture",
            "publication_year": 2026,
            "parse_status": "succeeded",
            "section_names": ["Results"],
            "cleaned_text_path": cleaned_path,
        }
    )
    metadata_path.write_text(
        json.dumps({"articles": articles}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _cleaned_text(title: str, sections: dict[str, str]) -> str:
    blocks = [title]
    blocks.extend(f"{section_title}\n{text}" for section_title, text in sections.items())
    return "\n\n".join(blocks) + "\n"
