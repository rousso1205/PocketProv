from __future__ import annotations

import csv
import json
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_consolidation import UniqueResidueEvidence
from pocket_platform.validation.case_study_evidence import CaseStudyEvidenceRecord
from pocket_platform.validation.case_study_mapping import run_case_study_residue_mapping


def test_sequence_aware_mapping_handles_literature_numbering_shift(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, target_sequence="AKD")
    _write_structure(tmp_path, {"A": [("ALA", 101, None), ("LYS", 102, None), ("ASP", 103, None)]})
    _write_unique_residues(tmp_path, [_unique("gsk3b-8vme:LYS2", "LYS", 2)])

    result = run_case_study_residue_mapping(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    mapping = result.mappings[0]
    assert mapping.mapping_status == "mapped"
    assert mapping.mapped_chain == "A"
    assert mapping.mapped_pdb_residue_number == 102
    assert mapping.mapping_method == "sequence_alignment_exact_residue"
    assert result.summary.mapping_rate == 1.0


def test_identity_mismatch_is_preserved_without_forcing_mapped_status(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, target_sequence="AKD")
    _write_structure(tmp_path, {"A": [("ALA", 101, None), ("ARG", 102, None), ("ASP", 103, None)]})
    _write_unique_residues(tmp_path, [_unique("gsk3b-8vme:LYS2", "LYS", 2)])

    result = run_case_study_residue_mapping(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    mapping = result.mappings[0]
    assert mapping.mapping_status == "identity_mismatch"
    assert mapping.mapped_pdb_residue_name == "ARG"
    assert mapping.residue_identity_agreement is False
    assert result.summary.identity_mismatches == 1
    assert result.summary.mapped_residues == 0


def test_absent_residue_remains_unmapped(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, target_sequence="AKD")
    _write_structure(tmp_path, {"A": [("ALA", 101, None), ("ASP", 103, None)]})
    _write_unique_residues(tmp_path, [_unique("gsk3b-8vme:LYS2", "LYS", 2)])

    result = run_case_study_residue_mapping(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.mappings[0].mapping_status == "unmapped"
    assert result.summary.unmapped_residues == 1


def test_equivalent_chain_mappings_are_preserved_as_ambiguous(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, target_sequence="AKD")
    _write_structure(
        tmp_path,
        {
            "A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)],
            "B": [("ALA", 10, None), ("LYS", 20, None), ("ASP", 30, None)],
        },
    )
    _write_unique_residues(tmp_path, [_unique("gsk3b-8vme:LYS2", "LYS", 2)])

    result = run_case_study_residue_mapping(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    mapping = result.mappings[0]
    assert mapping.mapping_status == "ambiguous"
    assert mapping.ambiguity_flag is True
    assert {candidate.chain_id for candidate in mapping.candidate_mappings} == {"A", "B"}
    assert result.selections == []


def test_insertion_code_survives_publication_mapping(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, target_sequence="AD")
    _write_structure(tmp_path, {"A": [("ALA", 132, None), ("ASP", 133, "A")]})
    _write_unique_residues(tmp_path, [_unique("gsk3b-8vme:ASP2", "ASP", 2)])

    result = run_case_study_residue_mapping(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    mapping = result.mappings[0]
    assert mapping.mapping_status == "mapped"
    assert mapping.mapped_pdb_residue_number == 133
    assert mapping.insertion_code == "A"
    assert result.structure_summary.insertion_codes_present == [
        {"chain_id": "A", "residue_number": 133, "insertion_code": "A"}
    ]
    assert result.selections[0].pymol_selection == "chain A and resi 133A"


def test_literature_support_metadata_survives_mapping(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, target_sequence="AKD")
    _write_structure(tmp_path, {"A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)]})
    residue = _unique(
        "gsk3b-8vme:LYS2",
        "LYS",
        2,
        support_category="mixed",
        supporting_article_count=2,
        crystallographic=True,
        mutagenesis=True,
    )
    _write_unique_residues(tmp_path, [residue])

    result = run_case_study_residue_mapping(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    mapping = result.mappings[0]
    assert mapping.supporting_article_count == 2
    assert mapping.support_category == "mixed"
    assert mapping.source_unique_residue.crystallographic_support is True
    assert mapping.source_unique_residue.mutagenesis_support is True
    assert result.summary.mapped_residues_with_crystallographic_support == 1
    assert result.summary.mapped_residues_with_mutagenesis_support == 1
    assert result.summary.mapped_residues_supported_by_at_least_2_articles == 1


def test_selection_is_derived_from_mapped_structure_identifier(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, target_sequence="AKD")
    _write_structure(tmp_path, {"A": [("ALA", 101, None), ("LYS", 102, None), ("ASP", 103, None)]})
    _write_unique_residues(tmp_path, [_unique("gsk3b-8vme:LYS2", "LYS", 2)])

    result = run_case_study_residue_mapping(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.selections[0].pymol_selection == "chain A and resi 102"
    assert "resi 2" not in result.selections[0].pymol_selection


def test_hetero_ligands_are_reported_descriptively_not_used_for_mapping(tmp_path: Path) -> None:
    config_path = _write_case_config(tmp_path, target_sequence="AKD")
    _write_structure(
        tmp_path,
        {"A": [("ALA", 1, None), ("LYS", 2, None), ("ASP", 3, None)]},
        heteros=[("LIG", "A", 900)],
    )
    _write_unique_residues(tmp_path, [_unique("gsk3b-8vme:LYS2", "LYS", 2)])

    result = run_case_study_residue_mapping(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.mappings[0].mapping_status == "mapped"
    assert result.structure_summary.hetero_residues_detected == [
        {"residue_name": "LIG", "chain_id": "A", "residue_number": 900, "role": "ligand"}
    ]
    mapping_json = (tmp_path / "case" / "mapping" / "residue_mapping.json").read_text(
        encoding="utf-8"
    )
    assert "999.000" not in mapping_json


def test_outputs_reconcile_use_relative_paths_and_do_not_touch_frozen_outputs(
    tmp_path: Path,
) -> None:
    frozen_summary = Path(
        "data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_summary.md"
    )
    before = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    config_path = _write_case_config(tmp_path, target_sequence="AKD")
    _write_structure(tmp_path, {"A": [("ALA", 101, None), ("LYS", 102, None), ("ASP", 103, None)]})
    _write_unique_residues(
        tmp_path,
        [
            _unique("gsk3b-8vme:LYS2", "LYS", 2),
            _unique("gsk3b-8vme:ARG9", "ARG", 9),
        ],
    )

    result = run_case_study_residue_mapping(
        config_path=config_path,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.total_unique_literature_residues == 2
    assert result.summary.mapped_residues == 1
    assert result.summary.unmapped_residues == 1
    csv_rows = list(
        csv.DictReader(
            (tmp_path / "case" / "mapping" / "residue_mapping.csv")
            .read_text(encoding="utf-8")
            .splitlines()
        )
    )
    assert [row["unique_residue_id"] for row in csv_rows] == [
        "gsk3b-8vme:LYS2",
        "gsk3b-8vme:ARG9",
    ]
    json_text = (tmp_path / "case" / "mapping" / "residue_mapping.json").read_text(
        encoding="utf-8"
    )
    assert str(tmp_path).replace("\\", "/") not in json_text.replace("\\", "/")
    after = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    assert after == before


def _write_case_config(tmp_path: Path, *, target_sequence: str | None) -> Path:
    case_root = tmp_path / "case"
    (case_root / "input").mkdir(parents=True)
    base = gsk3b_8vme_case_study_config()
    target_config = base.target_config.model_copy(
        update={
            "target_sequence": target_sequence,
            "target_sequence_id": "GSK3B-fixture" if target_sequence else None,
        }
    )
    config = base.model_copy(
        update={
            "case_study_root": "case",
            "structure_path": "input/8VME.pdb",
            "target_config": target_config,
        }
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    return config_path


def _write_unique_residues(tmp_path: Path, residues: list[UniqueResidueEvidence]) -> None:
    evidence_root = tmp_path / "case" / "evidence"
    evidence_root.mkdir(parents=True, exist_ok=True)
    (evidence_root / "unique_residue_evidence.json").write_text(
        json.dumps(
            {"unique_residues": [residue.model_dump(mode="json") for residue in residues]},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _unique(
    unique_id: str,
    residue_name: str,
    residue_number: int,
    *,
    support_category: str = "primary_experimental",
    supporting_article_count: int = 1,
    crystallographic: bool = False,
    mutagenesis: bool = False,
) -> UniqueResidueEvidence:
    record = CaseStudyEvidenceRecord(
        evidence_id=f"ev-{unique_id}",
        article_id="article-a",
        source_filename="paper.pdf",
        article_title="Fixture paper",
        section_title="Results",
        source_text=f"GSK3B {residue_name.title()}{residue_number} contacts ligand.",
        residue_raw=f"{residue_name.title()}{residue_number}",
        residue_name=residue_name,
        residue_number=residue_number,
        target_name="Glycogen synthase kinase-3 beta",
        target_attribution_status="target_attributed",
        target_attributed=True,
        evidence_type=(
            "crystallographic_structural"
            if crystallographic
            else "ligand_or_substrate_contact"
        ),
        experimental_method="X-ray crystallography",
        confidence=0.9,
        status="accepted",
    )
    evidence_types = ["ligand_or_substrate_contact"]
    if crystallographic:
        evidence_types.append("crystallographic_structural")
    if mutagenesis:
        evidence_types.append("mutagenesis")
    return UniqueResidueEvidence(
        unique_residue_id=unique_id,
        target_id="gsk3b-8vme",
        residue_name=residue_name,
        residue_number=residue_number,
        normalized_label=f"{residue_name}{residue_number}",
        total_mentions=1,
        supporting_article_count=supporting_article_count,
        supporting_article_ids=[f"article-{index}" for index in range(supporting_article_count)],
        evidence_record_ids=[record.evidence_id],
        evidence_records=[record],
        evidence_types=sorted(set(evidence_types)),
        experimental_methods=["X-ray crystallography"],
        support_category=support_category,  # type: ignore[arg-type]
        crystallographic_support=crystallographic,
        ligand_or_substrate_contact_support=True,
        catalytic_or_functional_support=False,
        mutagenesis_support=mutagenesis,
        regulatory_or_allosteric_support=False,
        review_support=False,
        computational_support=False,
        source_sections=["Results"],
        explicitly_reported_chains=[],
    )


def _write_structure(
    tmp_path: Path,
    chains: dict[str, list[tuple[str, int, str | None]]],
    *,
    heteros: list[tuple[str, str, int]] | None = None,
) -> None:
    lines: list[str] = ["HEADER    TEST STRUCTURE"]
    serial = 1
    x = 1.0
    for chain_id, residues in chains.items():
        for residue_name, residue_number, insertion_code in residues:
            for atom_name, element in (("N", "N"), ("CA", "C"), ("C", "C"), ("O", "O")):
                lines.append(
                    _atom_line(
                        "ATOM",
                        serial,
                        atom_name,
                        residue_name,
                        chain_id,
                        residue_number,
                        insertion_code,
                        x,
                        2.0,
                        3.0,
                        element,
                    )
                )
                serial += 1
                x += 1.0
    for residue_name, chain_id, residue_number in heteros or []:
        lines.append(
            _atom_line(
                "HETATM",
                serial,
                "C1",
                residue_name,
                chain_id,
                residue_number,
                None,
                999.0,
                999.0,
                999.0,
                "C",
            )
        )
        serial += 1
    lines.append("END")
    path = tmp_path / "case" / "input" / "8VME.pdb"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _atom_line(
    record: str,
    serial: int,
    atom_name: str,
    residue_name: str,
    chain_id: str,
    residue_number: int,
    insertion_code: str | None,
    x: float,
    y: float,
    z: float,
    element: str,
) -> str:
    return (
        f"{record:<6}{serial:5d} {atom_name:^4} {residue_name:>3} {chain_id:1}"
        f"{residue_number:4d}{insertion_code or ' ':1}   "
        f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00 20.00           {element:>2}"
    )
