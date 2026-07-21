from pathlib import Path
from shutil import copy2, copytree

import pytest

from pocket_platform.exceptions import FpocketMissingOutputError, MalformedFpocketOutputError
from pocket_platform.fpocket.parser import parse_fpocket_output
from pocket_platform.jobs.artifacts import create_file_artifact, load_manifest

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "fpocket"


def test_parse_valid_fpocket_output_preserves_candidates_and_artifacts(tmp_path: Path) -> None:
    job_directory, output_directory, output_artifact = prepare_output(tmp_path, "target_out")

    result = parse_fpocket_output(
        output_directory=output_directory,
        job_directory=job_directory,
        output_directory_artifact=output_artifact,
    )

    assert [candidate.candidate_id for candidate in result.candidates] == ["pocket1", "pocket2"]
    pocket1 = result.candidates[0]
    assert pocket1.descriptors.score == 0.0
    assert pocket1.descriptors.druggability_score == 0.75
    assert pocket1.descriptors.volume == 123.4
    assert pocket1.descriptors.alpha_sphere_count == 2
    assert len(pocket1.alpha_spheres) == 2
    assert pocket1.alpha_spheres[0].radius_angstrom == 1.4
    assert not pocket1.pocket_atom_file.path.is_absolute()
    assert any(file.artifact_type == "fpocket_alpha_spheres" for file in pocket1.source_files)

    residues = {
        (
            residue.chain_id,
            residue.residue_name,
            residue.residue_number,
            residue.insertion_code,
        )
        for residue in pocket1.residues
    }
    assert ("A", "LYS", 85, None) in residues
    assert ("A", "ASP", 133, "A") in residues
    assert ("", "GLY", 7, None) in residues
    assert len([residue for residue in pocket1.residues if residue.residue_name == "LYS"]) == 1
    assert len(result.pocket_atoms["pocket1"]) == 4
    assert load_manifest(job_directory)


def test_missing_descriptor_remains_none_with_reason(tmp_path: Path) -> None:
    job_directory, output_directory, output_artifact = prepare_output(tmp_path, "target_out")

    result = parse_fpocket_output(
        output_directory=output_directory,
        job_directory=job_directory,
        output_directory_artifact=output_artifact,
    )

    pocket2 = result.candidates[1]
    assert pocket2.descriptors.score is None
    assert pocket2.descriptors.volume == 0.0
    assert pocket2.descriptors.missing_descriptor_reasons["score"] == (
        "descriptor not present in Fpocket info file"
    )


def test_parse_nested_pockets_directory_layout(tmp_path: Path) -> None:
    job_directory, output_directory, output_artifact = prepare_output(tmp_path, "target_out")
    _move_pocket_files_to_nested_directory(output_directory)
    (output_directory / "pockets" / "pocket10_atm.pdb").write_text(
        (output_directory / "pockets" / "pocket2_atm.pdb").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (output_directory / "pockets" / "pocket10_vert.pqr").write_text(
        (output_directory / "pockets" / "pocket2_vert.pqr").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    with (output_directory / "target_info.txt").open("a", encoding="utf-8") as info_file:
        info_file.write("\nPocket 10 :\nScore : 0.5\n")

    result = parse_fpocket_output(
        output_directory=output_directory,
        job_directory=job_directory,
        output_directory_artifact=output_artifact,
    )

    assert [candidate.candidate_id for candidate in result.candidates] == [
        "pocket1",
        "pocket2",
        "pocket10",
    ]
    pocket1 = result.candidates[0]
    assert "pockets" in pocket1.pocket_atom_file.path.parts
    assert not pocket1.pocket_atom_file.path.is_absolute()
    assert any(
        file.artifact_type == "fpocket_alpha_spheres" and "pockets" in file.path.parts
        for file in result.source_files
    )


def test_duplicate_root_and_nested_pocket_files_are_rejected(tmp_path: Path) -> None:
    job_directory, output_directory, output_artifact = prepare_output(tmp_path, "target_out")
    nested_directory = output_directory / "pockets"
    nested_directory.mkdir()
    copy2(output_directory / "pocket1_atm.pdb", nested_directory / "pocket1_atm.pdb")

    with pytest.raises(MalformedFpocketOutputError, match="duplicate Fpocket atm file"):
        parse_fpocket_output(
            output_directory=output_directory,
            job_directory=job_directory,
            output_directory_artifact=output_artifact,
        )


def test_malformed_nested_pocket_filename_is_rejected(tmp_path: Path) -> None:
    job_directory = tmp_path / "job-1"
    output_directory = job_directory / "fpocket" / "target_out"
    nested_directory = output_directory / "pockets"
    nested_directory.mkdir(parents=True)
    (output_directory / "target_info.txt").write_text("Pocket 1 :\nScore : 1.0\n", encoding="utf-8")
    (nested_directory / "pocketX_atm.pdb").write_text(
        "ATOM      1  C   LYS A  85\n",
        encoding="utf-8",
    )
    output_artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=output_directory,
        artifact_type="fpocket_output_directory",
        provenance="test",
        artifact_id="fpocket:output_directory",
    )

    with pytest.raises(MalformedFpocketOutputError, match="malformed Fpocket pocket filename"):
        parse_fpocket_output(
            output_directory=output_directory,
            job_directory=job_directory,
            output_directory_artifact=output_artifact,
        )


def test_missing_output_directory_is_rejected(tmp_path: Path) -> None:
    job_directory = tmp_path / "job-1"
    job_directory.mkdir()
    output_artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=job_directory / "fpocket" / "missing_out",
        artifact_type="fpocket_output_directory",
        provenance="test",
        artifact_id="fpocket:output_directory",
    )

    with pytest.raises(FpocketMissingOutputError):
        parse_fpocket_output(
            output_directory=job_directory / "fpocket" / "missing_out",
            job_directory=job_directory,
            output_directory_artifact=output_artifact,
        )


def test_missing_expected_files_are_rejected(tmp_path: Path) -> None:
    job_directory = tmp_path / "job-1"
    output_directory = job_directory / "fpocket" / "target_out"
    output_directory.mkdir(parents=True)
    (output_directory / "target_info.txt").write_text("Pocket 1 :\nScore : 1.0\n", encoding="utf-8")
    output_artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=output_directory,
        artifact_type="fpocket_output_directory",
        provenance="test",
        artifact_id="fpocket:output_directory",
    )

    with pytest.raises(FpocketMissingOutputError, match=r"searched: .*pockets"):
        parse_fpocket_output(
            output_directory=output_directory,
            job_directory=job_directory,
            output_directory_artifact=output_artifact,
        )


def test_malformed_fpocket_output_raises_typed_error(tmp_path: Path) -> None:
    job_directory, output_directory, output_artifact = prepare_output(tmp_path, "malformed_out")

    with pytest.raises(MalformedFpocketOutputError):
        parse_fpocket_output(
            output_directory=output_directory,
            job_directory=job_directory,
            output_directory_artifact=output_artifact,
        )


def prepare_output(
    tmp_path: Path,
    fixture_name: str,
) -> tuple[Path, Path, object]:
    job_directory = tmp_path / "job-1"
    output_directory = job_directory / "fpocket" / "target_out"
    output_directory.parent.mkdir(parents=True)
    copytree(FIXTURE_DIR / fixture_name, output_directory)
    output_artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=output_directory,
        artifact_type="fpocket_output_directory",
        provenance="test",
        artifact_id="fpocket:output_directory",
    )
    return job_directory, output_directory, output_artifact


def _move_pocket_files_to_nested_directory(output_directory: Path) -> None:
    nested_directory = output_directory / "pockets"
    nested_directory.mkdir()
    for path in list(output_directory.glob("pocket*_*.*")):
        path.replace(nested_directory / path.name)
