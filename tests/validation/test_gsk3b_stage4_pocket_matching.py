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
from scripts.run_gsk3b_stage4_pocket_matching import run_stage4_gsk3b_pocket_matching


def test_stage4_parses_nested_fpocket_and_matches_equivalent_chain_pocket(
    tmp_path: Path,
) -> None:
    structure_path = write_structure(tmp_path / "input" / "6AE3.pdb")
    literature_path = write_refined_literature(tmp_path / "stage2" / "refined.json")
    stage3_dir = tmp_path / "stage3"
    run_stage3_gsk3b_structure_validation(
        structure_path=structure_path,
        refined_literature_path=literature_path,
        report_directory=stage3_dir,
        settings=settings(tmp_path),
    )
    fpocket_dir = write_fpocket_output(tmp_path / "input" / "6AE3_out")
    report_dir = tmp_path / "stage4"

    result = run_stage4_gsk3b_pocket_matching(
        structure_path=structure_path,
        fpocket_output_directory=fpocket_dir,
        refined_literature_path=literature_path,
        mapped_residues_path=stage3_dir / "mapped_residues.json",
        report_directory=report_dir,
        settings=settings(tmp_path),
    )

    metrics = json.loads((report_dir / "stage4_metrics.json").read_text(encoding="utf-8"))
    matches = json.loads((report_dir / "pocket_match_results.json").read_text(encoding="utf-8"))
    candidates = json.loads((report_dir / "fpocket_candidates.json").read_text(encoding="utf-8"))
    consolidation = json.loads(
        (report_dir / "unique_residue_consolidation.json").read_text(encoding="utf-8")
    )
    summary = (report_dir / "stage4_summary.md").read_text(encoding="utf-8")

    assert result.stage_passed is True
    assert metrics["parsed_fpocket_candidate_count"] == 3
    assert metrics["literature_mention_count"] == 9
    assert metrics["unique_literature_residue_count"] == 8
    assert metrics["mapped_chain_specific_residue_count"] == 32
    assert metrics["best_candidate_ids"] == ["pocket1"]
    assert metrics["best_primary_benchmark_recall"] == 1.0
    assert metrics["failed_scientific_checks"] == []
    assert len(consolidation) == 32
    assert all(not Path(item["path"]).is_absolute() for item in candidates["source_files"])

    pocket1 = matches["candidate_metrics"][0]
    assert pocket1["candidate_id"] == "pocket1"
    assert pocket1["primary_benchmark_recall"] == 1.0
    assert pocket1["unique_literature_residue_recall"] == 1.0
    assert pocket1["literature_mention_recall"] == 1.0
    assert pocket1["matched_chains"] == ["A"]
    assert pocket1["monomeric_or_multichain"] == "monomeric"
    assert pocket1["equivalent_chain_ambiguity"] is False
    assert sorted(pocket1["matched_primary_benchmark_residues"]) == [
        "ASN64",
        "ASP133",
        "CYS199",
        "GLY262",
        "LEU188",
        "LYS85",
        "VAL110",
        "VAL135",
    ]

    pocket2 = next(
        item for item in matches["candidate_metrics"] if item["candidate_id"] == "pocket2"
    )
    assert pocket2["matched_unique_residue_identities"] == ["LYS85"]
    assert pocket2["primary_benchmark_recall"] == 0.125

    pocket3 = next(item for item in candidates["candidates"] if item["candidate_id"] == "pocket3")
    assert pocket3["descriptors"]["score"] == 0.0
    assert pocket3["descriptors"]["druggability_score"] is None
    assert pocket3["descriptors"]["missing_descriptor_reasons"]["druggability_score"]

    assert "Stage 4 passed: yes" in summary
    assert "No pocket merging, ranking, grid generation" in summary
    assert str(tmp_path) not in summary


def test_stage4_duplicate_mentions_do_not_inflate_unique_recall(tmp_path: Path) -> None:
    structure_path = write_structure(tmp_path / "input" / "6AE3.pdb")
    literature_path = write_refined_literature(tmp_path / "stage2" / "refined.json")
    stage3_dir = tmp_path / "stage3"
    run_stage3_gsk3b_structure_validation(
        structure_path=structure_path,
        refined_literature_path=literature_path,
        report_directory=stage3_dir,
        settings=settings(tmp_path),
    )
    fpocket_dir = write_fpocket_output(tmp_path / "input" / "6AE3_out", partial_only=True)
    report_dir = tmp_path / "stage4"

    result = run_stage4_gsk3b_pocket_matching(
        structure_path=structure_path,
        fpocket_output_directory=fpocket_dir,
        refined_literature_path=literature_path,
        mapped_residues_path=stage3_dir / "mapped_residues.json",
        report_directory=report_dir,
        settings=settings(tmp_path),
    )

    matches = json.loads((report_dir / "pocket_match_results.json").read_text(encoding="utf-8"))
    pocket1 = matches["candidate_metrics"][0]

    assert result.stage_passed is False
    assert pocket1["matched_unique_residue_identities"] == ["GLY262"]
    assert pocket1["matched_mention_ids"] == ["candidate-0007", "candidate-0021"]
    assert pocket1["literature_mention_recall"] == 2 / 9
    assert pocket1["unique_literature_residue_recall"] == 1 / 8
    assert pocket1["primary_benchmark_recall"] == 0.125


def test_stage4_preserves_insertion_and_blank_chain_records(tmp_path: Path) -> None:
    structure_path = write_structure(tmp_path / "input" / "6AE3.pdb")
    literature_path = write_refined_literature(
        tmp_path / "stage2" / "refined.json",
        mentions=[mention("candidate-asp133a", "Asp133A", "ASP", 133, insertion_code="A")],
    )
    stage3_dir = tmp_path / "stage3"
    run_stage3_gsk3b_structure_validation(
        structure_path=structure_path,
        refined_literature_path=literature_path,
        report_directory=stage3_dir,
        settings=settings(tmp_path),
    )
    fpocket_dir = write_fpocket_output(tmp_path / "input" / "6AE3_out", insertion_case=True)
    report_dir = tmp_path / "stage4"

    run_stage4_gsk3b_pocket_matching(
        structure_path=structure_path,
        fpocket_output_directory=fpocket_dir,
        refined_literature_path=literature_path,
        mapped_residues_path=stage3_dir / "mapped_residues.json",
        report_directory=report_dir,
        settings=settings(tmp_path),
    )

    candidates = json.loads((report_dir / "fpocket_candidates.json").read_text(encoding="utf-8"))
    residues = candidates["candidates"][0]["residues"]

    assert any(item["insertion_code"] == "A" for item in residues)
    assert any(item["chain_id"] == "" for item in residues)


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
        mention("candidate-0019", "Asn64", "ASN", 64),
        mention("candidate-0018", "Lys85", "LYS", 85),
        mention("candidate-0010", "Val110", "VAL", 110),
        mention("candidate-0015", "Asp133", "ASP", 133),
        mention("candidate-0014", "Val135", "VAL", 135),
        mention("candidate-0011", "Leu188", "LEU", 188),
        mention("candidate-0012", "Cys199", "CYS", 199),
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


def write_structure(path: Path) -> Path:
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
    lines = ["HEADER    STAGE4 TEST STRUCTURE"]
    serial = 1
    for chain_index, chain_id in enumerate(("A", "B", "C", "D")):
        y = chain_index * 100.0
        for index, (residue_name, residue_number, insertion_code) in enumerate(residues):
            x = index * 10.0
            for atom_name, dx in (("N", 0.0), ("CA", 0.3), ("C", 0.6), ("O", 0.9)):
                lines.append(
                    atom_line(
                        serial=serial,
                        atom_name=atom_name,
                        residue_name=residue_name,
                        chain_id=chain_id,
                        residue_number=residue_number,
                        insertion_code=insertion_code,
                        x=x + dx,
                        y=y,
                    )
                )
                serial += 1
        lines.append("TER")
    lines.append("END")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_fpocket_output(
    directory: Path,
    *,
    partial_only: bool = False,
    insertion_case: bool = False,
) -> Path:
    pockets = directory / "pockets"
    pockets.mkdir(parents=True, exist_ok=True)
    if insertion_case:
        info = "Pocket 1 :\n\tScore : 1.0\n\tNumber of Alpha Spheres : 1\n"
        (directory / "6AE3_info.txt").write_text(info, encoding="utf-8")
        (pockets / "pocket1_atm.pdb").write_text(
            "\n".join(
                [
                    fpocket_atom(1, "OD1", "ASP", "A", 133, 40.0, insertion_code="A"),
                    fpocket_atom(2, "CA", "GLY", "", 7, 99.0),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        (pockets / "pocket1_vert.pqr").write_text(
            fpocket_atom(1, "AP", "STP", "A", 1, 40.0, radius=2.0) + "\n",
            encoding="utf-8",
        )
        return directory

    info = "\n\n".join(
        [
            (
                "Pocket 1 :\n"
                "\tScore : 0.0\n"
                "\tDruggability Score : 0.80\n"
                "\tPocket volume (Monte Carlo) : 200.0\n"
                "\tNumber of Alpha Spheres : 8\n"
                "\tMean alpha-sphere radius : 1.5\n"
            ),
            (
                "Pocket 2 :\n"
                "\tDruggability Score : 0.10\n"
                "\tPocket volume (Monte Carlo) : 0.0\n"
            ),
            "Pocket 3 :\n\tScore : 0.0\n",
        ]
    )
    (directory / "6AE3_info.txt").write_text(info, encoding="utf-8")
    full_residues = [
        ("ASN", 64, 0.0),
        ("LYS", 85, 10.0),
        ("VAL", 110, 20.0),
        ("ASP", 133, 30.0),
        ("VAL", 135, 50.0),
        ("LEU", 188, 60.0),
        ("CYS", 199, 70.0),
        ("GLY", 262, 80.0),
    ]
    if partial_only:
        full_residues = [("GLY", 262, 80.0)]
    write_pocket_files(pockets, 1, full_residues)
    write_pocket_files(pockets, 2, [("LYS", 85, 10.0)])
    (pockets / "pocket3_atm.pdb").write_text(
        fpocket_atom(1, "CA", "ALA", "A", 300, 70.0) + "\n",
        encoding="utf-8",
    )
    (pockets / "pocket3_vert.pqr").write_text("", encoding="utf-8")
    return directory


def write_pocket_files(
    pockets: Path,
    pocket_number: int,
    residues: list[tuple[str, int, float]],
) -> None:
    atoms = [
        fpocket_atom(index, "CA", residue_name, "A", residue_number, x)
        for index, (residue_name, residue_number, x) in enumerate(residues, start=1)
    ]
    verts = [
        fpocket_atom(index, "AP", "STP", "A", index, x + 0.4, radius=1.6)
        for index, (_, _, x) in enumerate(residues, start=1)
    ]
    (pockets / f"pocket{pocket_number}_atm.pdb").write_text(
        "\n".join(atoms) + "\n",
        encoding="utf-8",
    )
    (pockets / f"pocket{pocket_number}_vert.pqr").write_text(
        "\n".join(verts) + "\n",
        encoding="utf-8",
    )


def atom_line(
    *,
    serial: int,
    atom_name: str,
    residue_name: str,
    chain_id: str,
    residue_number: int,
    insertion_code: str,
    x: float,
    y: float,
) -> str:
    element = atom_name[0]
    return (
        f"ATOM  {serial:5d} {atom_name:^4s} {residue_name:>3s} {chain_id}"
        f"{residue_number:4d}{insertion_code:1s}   "
        f"{x:8.3f}{y:8.3f}{0.0:8.3f}{1.0:6.2f}{20.0:6.2f}          "
        f"{element:>2s}"
    )


def fpocket_atom(
    serial: int,
    atom_name: str,
    residue_name: str,
    chain_id: str,
    residue_number: int,
    x: float,
    *,
    insertion_code: str = "",
    radius: float | None = None,
) -> str:
    if radius is None:
        return atom_line(
            serial=serial,
            atom_name=atom_name,
            residue_name=residue_name,
            chain_id=chain_id,
            residue_number=residue_number,
            insertion_code=insertion_code,
            x=x,
            y=0.0,
        )
    return (
        f"ATOM  {serial:5d} {atom_name:^4s} {residue_name:>3s} {chain_id}"
        f"{residue_number:4d}{insertion_code:1s}   "
        f"{x:8.3f}{0.0:8.3f}{0.0:8.3f}{0.0:6.2f}{radius:5.2f}"
    )


def settings(tmp_path: Path) -> AppSettings:
    return AppSettings(
        file_inputs=FileInputSettings(
            maximum_structure_size_mb=2,
            job_root_directory=tmp_path / "jobs",
        )
    )
