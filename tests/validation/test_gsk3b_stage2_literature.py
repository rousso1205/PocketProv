import json
from pathlib import Path

import pytest

from pocket_platform.config import AppSettings, FileInputSettings, LLMSettings
from pocket_platform.llm.fake_client import FakeLLMClient
from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureExtractionResult,
    PaperRelevance,
    RejectedResidueMention,
    StructuredArticle,
    StructuredSection,
)
from scripts.run_gsk3b_stage2_literature import (
    TARGET_ALIASES,
    TARGET_NAME,
    Stage2ValidationError,
    run_stage2_gsk3b_literature,
)


def test_stage2_relevant_gsk3b_article_writes_all_outputs(tmp_path: Path) -> None:
    article_path = write_article(tmp_path)
    report_dir = tmp_path / "reports" / "stage2"

    result = run_stage2_gsk3b_literature(
        structured_article_path=article_path,
        report_directory=report_dir,
        settings=settings(tmp_path),
        llm_client=FakeLLMClient(success_responses()),
    )

    assert result.stage_passed is True
    assert result.technical_execution_passed is True
    assert result.scientific_validation_passed is True
    assert set(result.outputs) == {
        "relevance",
        "residue_candidates",
        "initial_extraction",
        "filtered_mentions",
        "target_attribution",
        "refined_literature_pockets",
        "change_log",
        "summary",
    }
    assert all(path.exists() for path in result.outputs.values())
    assert {path.name for path in report_dir.iterdir()} == {
        "relevance.json",
        "residue_candidates.json",
        "initial_extraction.json",
        "filtered_mentions.json",
        "target_attribution.json",
        "refined_literature_pockets.json",
        "change_log.json",
        "stage2_summary.md",
    }

    summary = (report_dir / "stage2_summary.md").read_text(encoding="utf-8")
    assert "Relevance decision: relevant" in summary
    assert "Technical execution passed: yes" in summary
    assert "Scientific validation passed: yes" in summary
    assert "Deterministic residue-like candidates:" in summary
    assert "Target-attribution regression: passed" in summary
    assert "Stage 2 passed: yes" in summary
    assert str(tmp_path) not in summary
    assert "No structure parsing, sequence mapping, Fpocket" in summary


def test_irrelevant_decision_stops_extraction_and_preserves_partial_outputs(tmp_path: Path) -> None:
    article_path = write_article(tmp_path)
    report_dir = tmp_path / "reports" / "stage2"

    with pytest.raises(Stage2ValidationError) as error:
        run_stage2_gsk3b_literature(
            structured_article_path=article_path,
            report_directory=report_dir,
            settings=settings(tmp_path),
            llm_client=FakeLLMClient([irrelevant().model_dump_json()]),
        )

    assert error.value.failure_kind == "irrelevant_article"
    assert (report_dir / "relevance.json").exists()
    assert (report_dir / "residue_candidates.json").exists()
    assert (report_dir / "stage2_summary.md").exists()
    assert not (report_dir / "initial_extraction.json").exists()


def test_stage2_retains_expected_residues_and_preserves_evidence(tmp_path: Path) -> None:
    report_dir = run_success(tmp_path)
    refined = json.loads((report_dir / "refined_literature_pockets.json").read_text())
    accepted = refined["accepted_mentions"]
    notations = {item["source_notation"] for item in accepted}
    expected = {"Asn64", "Lys85", "Val110", "Asp133", "Val135", "Leu188", "Cys199", "Gly262"}

    assert expected <= notations
    assert all(item["evidence"]["text"] for item in accepted)
    assert all(item["residue"]["chain_id"] is None for item in accepted)


def test_stage2_rejects_his6_ligand_atoms_and_comparison_residues(tmp_path: Path) -> None:
    report_dir = run_success(tmp_path)
    filtered = json.loads((report_dir / "filtered_mentions.json").read_text())
    attribution = json.loads((report_dir / "target_attribution.json").read_text())

    filtered_rejected = {
        item["source_notation"]: item["reason"] for item in filtered["rejected_mentions"]
    }
    assert filtered_rejected["His6"] == "expression_tag_artifact"
    assert filtered_rejected["C-4'"] == "ligand_atom_position"
    assert filtered_rejected["P21"] == "crystallographic_space_group"

    accepted = {
        item["source_notation"]: item["attributed_target"]
        for item in attribution["accepted_mentions"]
    }
    rejected = {
        item["source_notation"]: item["attributed_target"]
        for item in attribution["rejected_mentions"]
    }
    assert accepted["Asn64"] == TARGET_NAME
    assert rejected["Glu64"] == "DAPK1"
    assert rejected["Phe162"] == "DAPK1"


def test_stage2_refinement_change_log_is_preserved(tmp_path: Path) -> None:
    report_dir = run_success(tmp_path)
    change_log = json.loads((report_dir / "change_log.json").read_text())
    summary = (report_dir / "stage2_summary.md").read_text(encoding="utf-8")

    assert change_log == [
        {
            "change_type": "duplicate_pocket_merged",
            "description": "Merged duplicate ATP and adenine-binding pocket descriptions.",
            "related_id": "pocket-atp",
        }
    ]
    assert "duplicate_pocket_merged" in summary


def test_malformed_refinement_pdb_residues_trigger_fallback_and_pass(
    tmp_path: Path,
) -> None:
    article_path = write_article(tmp_path)
    report_dir = tmp_path / "reports" / "stage2"
    result = run_stage2_gsk3b_literature(
        structured_article_path=article_path,
        report_directory=report_dir,
        settings=settings(tmp_path),
        llm_client=FakeLLMClient(
            [
                relevance().model_dump_json(),
                extraction_result().model_dump_json(),
                malformed_pdb_refinement_payload(),
            ]
        ),
    )

    refined = json.loads((report_dir / "refined_literature_pockets.json").read_text())
    summary = (report_dir / "stage2_summary.md").read_text(encoding="utf-8")

    assert result.technical_execution_passed is True
    assert result.scientific_validation_passed is True
    assert result.stage_passed is True
    assert refined["accepted_mentions"]
    assert "PDB" not in {item["source_notation"] for item in refined["accepted_mentions"]}
    assert "Scientific validation passed: yes" in summary
    assert "fallback_policy_invoked: yes" in summary
    assert "fallback_reason: no_valid_candidate_assignments" in summary
    assert "fallback_source_stage: target_attribution_and_initial_extraction" in summary
    assert "Failed Scientific Checks\n- None" in summary


def test_stage2_extraction_failure_preserves_relevance_only(tmp_path: Path) -> None:
    article_path = write_article(tmp_path)
    report_dir = tmp_path / "reports" / "stage2"

    with pytest.raises(Stage2ValidationError) as error:
        run_stage2_gsk3b_literature(
            structured_article_path=article_path,
            report_directory=report_dir,
            settings=settings(tmp_path),
            llm_client=FakeLLMClient([relevance().model_dump_json(), "not json", "still bad"]),
        )

    assert error.value.failure_kind == "extraction_schema_failure"
    assert (report_dir / "relevance.json").exists()
    assert (report_dir / "residue_candidates.json").exists()
    assert (report_dir / "stage2_summary.md").exists()
    assert not (report_dir / "filtered_mentions.json").exists()


def test_fallback_cannot_pass_without_valid_pre_refinement_acceptance(tmp_path: Path) -> None:
    article_path = write_article(tmp_path)
    report_dir = tmp_path / "reports" / "stage2"
    extraction = comparison_only_extraction_result()
    result = run_stage2_gsk3b_literature(
        structured_article_path=article_path,
        report_directory=report_dir,
        settings=settings(tmp_path),
        llm_client=FakeLLMClient(
            [
                relevance().model_dump_json(),
                extraction.model_dump_json(),
                malformed_pdb_refinement_payload(),
            ]
        ),
    )

    summary = (report_dir / "stage2_summary.md").read_text(encoding="utf-8")

    assert result.technical_execution_passed is True
    assert result.scientific_validation_passed is False
    assert result.stage_passed is False
    assert "fallback_policy_invoked: yes" in summary
    assert "no_final_accepted_protein_residue" in summary


def test_stage2_summary_is_deterministic(tmp_path: Path) -> None:
    first = run_success(tmp_path / "first")
    second = run_success(tmp_path / "second")

    assert (first / "stage2_summary.md").read_text(encoding="utf-8") == (
        second / "stage2_summary.md"
    ).read_text(encoding="utf-8")


def run_success(tmp_path: Path) -> Path:
    article_path = write_article(tmp_path)
    report_dir = tmp_path / "reports" / "stage2"
    run_stage2_gsk3b_literature(
        structured_article_path=article_path,
        report_directory=report_dir,
        settings=settings(tmp_path),
        llm_client=FakeLLMClient(success_responses()),
    )
    return report_dir


def success_responses() -> list[str]:
    extraction = extraction_result()
    return [
        relevance().model_dump_json(),
        extraction.model_dump_json(),
        refinement_payload(extraction),
    ]


def article() -> StructuredArticle:
    comparison = (
        "The C-4' of morin bound GSK3B binds to the carboxyl group of Asn64, "
        "whereas those that bound DAPK1 bound to the ε2 oxygen of Glu64 and "
        "the amino group of Phe162."
    )
    return StructuredArticle(
        metadata={
            "paper_id": "gsk3b-stage1",
            "title": "Morin binding observations for GSK3B",
        },
        sections=[
            StructuredSection(
                section_id="abstract-0001",
                title="Abstract",
                section_type="abstract",
                text="GSK3B was discussed with morin residue-level pocket evidence.",
            ),
            StructuredSection(
                section_id="section-0001",
                title="Results",
                section_type="body",
                text=(
                    "Morin binds the ATP-binding pocket of GSK3B near Lys85, "
                    "Val110, Asp133, Val135, Leu188, Cys199, and Gly262. "
                    f"{comparison} His6, P21, and C-4' are artifact-like notations."
                ),
            ),
        ],
        source_artifact_id="grobid:tei:test",
    )


def relevance() -> PaperRelevance:
    evidence_text = "Morin binds the ATP-binding pocket of GSK3B near Lys85"
    return PaperRelevance(
        paper_id="gsk3b-stage1",
        is_relevant=True,
        target_matches=True,
        contains_residue_level_binding_evidence=True,
        confidence=0.92,
        evidence=[
            EvidenceSpan(
                text=evidence_text,
                source_id="section-0001",
                section_title="Results",
            )
        ],
        reason="contains target small-molecule binding pocket evidence",
    )


def irrelevant() -> PaperRelevance:
    return PaperRelevance(
        paper_id="gsk3b-stage1",
        is_relevant=False,
        target_matches=False,
        contains_residue_level_binding_evidence=False,
        confidence=0.8,
        evidence=[],
        reason="wrong protein",
    )


def extraction_result() -> LiteratureExtractionResult:
    mentions = [
        mention("Asn64", "ASN", 64, comparison_sentence(), mention_id="candidate-0009"),
        mention(
            "Lys85",
            "LYS",
            85,
            "GSK3B morin binding involves Lys85.",
            mention_id="candidate-0001",
        ),
        mention(
            "Val110",
            "VAL",
            110,
            "GSK3B morin binding involves Val110.",
            mention_id="candidate-0002",
        ),
        mention(
            "Asp133",
            "ASP",
            133,
            "GSK3B morin binding involves Asp133.",
            mention_id="candidate-0003",
        ),
        mention(
            "Val135",
            "VAL",
            135,
            "GSK3B morin binding involves Val135.",
            mention_id="candidate-0004",
        ),
        mention(
            "Leu188",
            "LEU",
            188,
            "GSK3B morin binding involves Leu188.",
            mention_id="candidate-0005",
        ),
        mention(
            "Cys199",
            "CYS",
            199,
            "GSK3B morin binding involves Cys199.",
            mention_id="candidate-0006",
        ),
        mention(
            "Gly262",
            "GLY",
            262,
            "GSK3B interface evidence involves Gly262.",
            mention_id="candidate-0007",
        ),
        mention("Glu64", "GLU", 64, comparison_sentence(), mention_id="candidate-0010"),
        mention("Phe162", "PHE", 162, comparison_sentence(), mention_id="candidate-0011"),
        mention("His6", "HIS", 6, "A His6 tag was used for expression."),
        mention("P21", "UNK", 21, "The crystal belonged to space group P21.", standard=False),
        mention("C-4'", "UNK", 4, "The C-4' of morin is a ligand atom.", standard=False),
    ]
    pocket = ExtractedLiteraturePocket(
        pocket_id="pocket-atp",
        name="ATP-binding pocket",
        description="Morin binding site described in the article.",
        evidence=[evidence("Morin binds the ATP-binding pocket of GSK3B.")],
        residue_mentions=mentions,
    )
    return LiteratureExtractionResult(
        article_id="gsk3b-stage1",
        relevance=relevance(),
        pockets=[pocket],
        rejected_mentions=[],
    )


def comparison_only_extraction_result() -> LiteratureExtractionResult:
    pocket = ExtractedLiteraturePocket(
        pocket_id="pocket-comparison",
        name="Comparison pocket",
        description="Comparison residues only.",
        evidence=[evidence(comparison_sentence())],
        residue_mentions=[
            mention("Glu64", "GLU", 64, comparison_sentence(), mention_id="candidate-0010"),
            mention("Phe162", "PHE", 162, comparison_sentence(), mention_id="candidate-0011"),
        ],
    )
    return LiteratureExtractionResult(
        article_id="gsk3b-stage1",
        relevance=relevance(),
        pockets=[pocket],
        rejected_mentions=[],
    )


def refinement_payload(extraction: LiteratureExtractionResult) -> str:
    accepted = [
        item
        for item in extraction.pockets[0].residue_mentions
        if item.source_notation
        in {"Asn64", "Lys85", "Val110", "Asp133", "Val135", "Leu188", "Cys199", "Gly262"}
    ]
    accepted = [
        item.model_copy(update={"attributed_target": TARGET_NAME})
        for item in accepted
    ]
    pocket = ExtractedLiteraturePocket(
        pocket_id="pocket-atp",
        name="ATP/adenine-binding pocket",
        description="Merged duplicate descriptions of the same morin ATP-binding pocket.",
        evidence=[evidence("Morin binds the ATP-binding pocket of GSK3B.")],
        residue_mentions=accepted,
    )
    return json.dumps(
        {
            "refinement": {
                "article_id": "gsk3b-stage1",
                "requested_target": TARGET_NAME,
                "target_aliases": TARGET_ALIASES,
                "accepted_mentions": [item.model_dump(mode="json") for item in accepted],
                "literature_pockets": [pocket.model_dump(mode="json")],
            },
            "change_log": [
                {
                    "change_type": "duplicate_pocket_merged",
                    "description": "Merged duplicate ATP and adenine-binding pocket descriptions.",
                    "related_id": "pocket-atp",
                }
            ],
        }
    )


def malformed_pdb_refinement_payload() -> str:
    bad_mentions = [
        ExtractedResidueMention(
            mention_id="1",
            residue=ResidueIdentity(residue_name="GLY", residue_number=64),
            source_notation="PDB",
            attributed_target=TARGET_NAME,
            confidence=0.8,
            evidence=evidence("Refinement change-log style text, not a candidate clause."),
            pocket_name="Morin Binding Pocket",
        ),
        ExtractedResidueMention(
            mention_id="2",
            residue=ResidueIdentity(residue_name="PHE", residue_number=162),
            source_notation="PDB",
            attributed_target=TARGET_NAME,
            confidence=0.8,
            evidence=evidence("Refinement change-log style text, not a candidate clause."),
            pocket_name="Morin Binding Pocket",
        ),
    ]
    pockets = [
        ExtractedLiteraturePocket(
            pocket_id="1",
            name="ADP Binding Pocket",
            description=None,
            evidence=[evidence("Generic ADP pocket statement.")],
            residue_mentions=[],
        ),
        ExtractedLiteraturePocket(
            pocket_id="2",
            name="Morin Binding Pocket",
            description=None,
            evidence=[evidence("Generic morin pocket statement.")],
            residue_mentions=[],
        ),
    ]
    return json.dumps(
        {
            "refinement": {
                "article_id": "gsk3b-stage1",
                "requested_target": TARGET_NAME,
                "target_aliases": TARGET_ALIASES,
                "accepted_mentions": [item.model_dump(mode="json") for item in bad_mentions],
                "literature_pockets": [item.model_dump(mode="json") for item in pockets],
            },
            "change_log": [
                {
                    "change_type": "residue_added",
                    "description": "Added generic PDB residue text.",
                    "related_id": None,
                }
            ],
        }
    )


def mention(
    notation: str,
    residue_name: str,
    residue_number: int,
    text: str,
    *,
    standard: bool = True,
    mention_id: str | None = None,
) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=mention_id or f"mention-{notation}",
        residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            is_standard_amino_acid=standard,
            non_standard_label=None if standard else "artifact-like notation",
        ),
        source_notation=notation,
        attributed_target="unknown",
        confidence=0.8,
        evidence=evidence(text),
        pocket_name="ATP-binding pocket",
    )


def rejected_artifact(notation: str, reason: str, mention_id: str) -> RejectedResidueMention:
    return RejectedResidueMention(
        mention_id=mention_id,
        source_notation=notation,
        normalized_residue=None,
        evidence=evidence(f"{notation} was rejected as an artifact."),
        reason=reason,
    )


def rejected_comparison(notation: str, mention_id: str) -> RejectedResidueMention:
    return RejectedResidueMention(
        mention_id=mention_id,
        source_notation=notation,
        normalized_residue=None,
        evidence=evidence(comparison_sentence()),
        reason="comparison_protein_residue",
        attributed_target="DAPK1",
    )


def comparison_sentence() -> str:
    return (
        "The C-4' of morin bound GSK3B binds to the carboxyl group of Asn64, "
        "whereas those that bound DAPK1 bound to the ε2 oxygen of Glu64 and "
        "the amino group of Phe162."
    )


def evidence(text: str) -> EvidenceSpan:
    return EvidenceSpan(text=text, source_id="section-0001", section_title="Results")


def write_article(tmp_path: Path) -> Path:
    path = tmp_path / "stage1" / "structured_article.json"
    path.parent.mkdir(parents=True)
    path.write_text(article().model_dump_json(indent=2), encoding="utf-8")
    return path


def settings(tmp_path: Path) -> AppSettings:
    return AppSettings(
        file_inputs=FileInputSettings(job_root_directory=tmp_path / "jobs"),
        llm=LLMSettings(provider_name="fake", model_name="fake-model"),
    )
