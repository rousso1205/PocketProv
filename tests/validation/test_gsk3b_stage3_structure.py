import json
from pathlib import Path

from pocket_platform.config import AppSettings, FileInputSettings
from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureRefinementResult,
)
from scripts.run_gsk3b_stage3_structure import run_stage3_gsk3b_structure_validation


def test_stage3_maps_stage2_residues_to_equivalent_chains(tmp_path: Path) -> None:
    structure_path = write_stage3_pdb(tmp_path / "input" / "6AE3.pdb")
    literature_path = write_refined_literature(tmp_path / "stage2" / "refined.json")
    report_dir = tmp_path / "stage3"

    result = run_stage3_gsk3b_structure_validation(
        structure_path=structure_path,
        refined_literature_path=literature_path,
        report_directory=report_dir,
        settings=settings(tmp_path),
    )

    mapped = json.loads((report_dir / "mapped_residues.json").read_text(encoding="utf-8"))
    summary = (report_dir / "structure_validation.md").read_text(encoding="utf-8")

    assert result.stage_passed is True
    assert set(result.outputs) == {
        "parsed_structure_summary",
        "mapped_residues",
        "summary",
    }
    assert mapped["metrics"]["literature_mention_count"] == 9
    assert mapped["metrics"]["unique_literature_residue_count"] == 8
    assert mapped["metrics"]["mapped_mention_count"] == 9
    assert mapped["metrics"]["mapped_unique_residue_count"] == 8
    assert mapped["metrics"]["mapping_completeness"] == 1.0
    assert mapped["metrics"]["unique_residue_mapping_completeness"] == 1.0
    assert mapped["metrics"]["ambiguous_mapping_count"] == 9
    assert mapped["metrics"]["mapped_chain_ids"] == ["A", "B"]
    first_mapping = mapped["mapping_result"]["residue_mappings"][0]
    assert first_mapping["is_ambiguous"] is True
    assert first_mapping["selected_candidate"] is None
    assert {item["mapped_residue"]["chain_id"] for item in first_mapping["candidates"]} == {
        "A",
        "B",
    }
    assert "Stage 3 passed: yes" in summary
    assert "Lys85: mapped" in summary
    assert str(tmp_path) not in summary


def test_stage3_preserves_insertion_codes_in_mapping(tmp_path: Path) -> None:
    structure_path = write_stage3_pdb(tmp_path / "input" / "6AE3.pdb")
    literature_path = write_refined_literature(
        tmp_path / "stage2" / "refined.json",
        mentions=[mention("m-asp133a", "Asp133A", "ASP", 133, insertion_code="A")],
    )
    report_dir = tmp_path / "stage3"

    run_stage3_gsk3b_structure_validation(
        structure_path=structure_path,
        refined_literature_path=literature_path,
        report_directory=report_dir,
        settings=settings(tmp_path),
    )

    mapped = json.loads((report_dir / "mapped_residues.json").read_text(encoding="utf-8"))
    candidates = mapped["mapping_result"]["residue_mappings"][0]["candidates"]

    assert {item["mapped_residue"]["insertion_code"] for item in candidates} == {"A"}


def test_stage3_fails_when_no_literature_residues_are_available(tmp_path: Path) -> None:
    structure_path = write_stage3_pdb(tmp_path / "input" / "6AE3.pdb")
    literature_path = write_refined_literature(tmp_path / "stage2" / "refined.json", mentions=[])
    report_dir = tmp_path / "stage3"

    result = run_stage3_gsk3b_structure_validation(
        structure_path=structure_path,
        refined_literature_path=literature_path,
        report_directory=report_dir,
        settings=settings(tmp_path),
    )

    mapped = json.loads((report_dir / "mapped_residues.json").read_text(encoding="utf-8"))

    assert result.stage_passed is False
    assert mapped["metrics"]["literature_mention_count"] == 0
    assert mapped["metrics"]["mapping_completeness"] == 0.0


def write_refined_literature(
    path: Path,
    *,
    mentions: list[ExtractedResidueMention] | None = None,
) -> Path:
    accepted = mentions if mentions is not None else stage2_mentions()
    pocket = ExtractedLiteraturePocket(
        pocket_id="pocket-atp",
        name="Literature-supported binding pocket",
        evidence=[EvidenceSpan(text="Evidence for the pocket.", source_id="section-1")],
        residue_mentions=accepted,
    )
    result = LiteratureRefinementResult(
        article_id="paper-1",
        requested_target="Glycogen synthase kinase-3 beta",
        target_aliases=["GSK3B"],
        accepted_mentions=accepted,
        rejected_mentions=[],
        literature_pockets=[pocket],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return path


def stage2_mentions() -> list[ExtractedResidueMention]:
    return [
        mention("candidate-0018", "Lys85", "LYS", 85),
        mention("candidate-0010", "Val110", "VAL", 110),
        mention("candidate-0015", "Asp133", "ASP", 133),
        mention("candidate-0014", "Val135", "VAL", 135),
        mention("candidate-0011", "Leu188", "LEU", 188),
        mention("candidate-0012", "Cys199", "CYS", 199),
        mention("candidate-0019", "Asn64", "ASN", 64),
        mention("candidate-0021", "Gly262", "GLY", 262),
        mention("candidate-0007", "Gly262", "GLY", 262),
    ]


def mention(
    mention_id: str,
    notation: str,
    residue_name: str,
    residue_number: int,
    *,
    insertion_code: str | None = None,
) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=mention_id,
        residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            insertion_code=insertion_code,
        ),
        source_notation=notation,
        attributed_target="Glycogen synthase kinase-3 beta",
        confidence=0.9,
        evidence=EvidenceSpan(text=f"{notation} evidence.", source_id="section-1"),
        pocket_name="Literature-supported binding pocket",
    )


def write_stage3_pdb(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    residues = [
        ("ASN", 64, ""),
        ("LYS", 85, ""),
        ("VAL", 110, ""),
        ("ASP", 133, ""),
        ("ASP", 133, "A"),
        ("VAL", 135, ""),
        ("LEU", 188, ""),
        ("CYS", 199, ""),
        ("GLY", 262, ""),
    ]
    lines: list[str] = ["HEADER    STAGE3 TEST STRUCTURE"]
    serial = 1
    for chain_id in ("A", "B"):
        for index, (residue_name, residue_number, insertion_code) in enumerate(residues):
            x = 10.0 + index
            for atom_name, dx in (("N", 0.0), ("CA", 0.2), ("C", 0.4), ("O", 0.6)):
                lines.append(
                    _atom_line(
                        serial=serial,
                        atom_name=atom_name,
                        residue_name=residue_name,
                        chain_id=chain_id,
                        residue_number=residue_number,
                        insertion_code=insertion_code,
                        x=x + dx,
                    )
                )
                serial += 1
        lines.append("TER")
    lines.append("END")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _atom_line(
    *,
    serial: int,
    atom_name: str,
    residue_name: str,
    chain_id: str,
    residue_number: int,
    insertion_code: str,
    x: float,
) -> str:
    element = atom_name[0]
    return (
        f"ATOM  {serial:5d} {atom_name:^4s} {residue_name:>3s} {chain_id}"
        f"{residue_number:4d}{insertion_code:1s}   "
        f"{x:8.3f}{20.0:8.3f}{30.0:8.3f}{1.0:6.2f}{20.0:6.2f}          "
        f"{element:>2s}"
    )


def settings(tmp_path: Path) -> AppSettings:
    return AppSettings(
        file_inputs=FileInputSettings(
            maximum_structure_size_mb=2,
            job_root_directory=tmp_path / "jobs",
        )
    )
