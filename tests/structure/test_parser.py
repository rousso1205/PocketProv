from pathlib import Path

import pytest

from pocket_platform.config import AppSettings, FileInputSettings
from pocket_platform.exceptions import InputValidationError, SchemaValidationError
from pocket_platform.jobs.manager import JobManager
from pocket_platform.schemas.common import FileArtifact
from pocket_platform.structure.parser import StructureParser

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "structure"


def make_manager(tmp_path: Path) -> JobManager:
    settings = AppSettings(
        file_inputs=FileInputSettings(
            maximum_pdf_size_mb=1,
            maximum_structure_size_mb=1,
            job_root_directory=tmp_path / "data" / "jobs",
        )
    )
    return JobManager(settings)


def save_structure_fixture(
    manager: JobManager,
    job_id: str,
    fixture_name: str,
    uploaded_name: str | None = None,
) -> FileArtifact:
    return manager.save_input_file(
        job_id,
        uploaded_name or fixture_name,
        (FIXTURE_DIR / fixture_name).read_bytes(),
        provenance="test_fixture",
    )


def test_valid_pdb_preserves_residues_models_chains_and_hetero_compounds(
    tmp_path: Path,
) -> None:
    manager = make_manager(tmp_path)
    workspace = manager.create_job("job-1")
    artifact = save_structure_fixture(manager, "job-1", "valid_structure.pdb")

    result = StructureParser(manager).parse_structure("job-1", artifact)

    assert result.summary.metadata.structure_id == "valid_structure"
    assert result.summary.metadata.file_format == "pdb"
    assert result.summary.metadata.source_artifact_id == artifact.artifact_id
    assert result.model_ids == ["1", "2"]
    assert not result.source_artifact.path.is_absolute()
    assert (workspace.job_directory / result.source_artifact.path).exists()

    sequences = {chain.chain_id: chain.sequence for chain in result.summary.chains}
    assert sequences["A"] == "AKD"
    assert sequences["B"] == "V"
    assert sequences[""] == "G"
    assert sequences["C"] == "M"

    asp133a = next(
        residue
        for residue in result.summary.residues
        if residue.identity.residue_name == "ASP" and residue.identity.residue_number == 133
    )
    assert asp133a.identity.insertion_code == "A"

    ala85 = next(
        residue
        for residue in result.summary.residues
        if residue.identity.residue_name == "ALA" and residue.identity.residue_number == 85
    )
    assert ala85.representative_coordinate is not None
    assert ala85.representative_coordinate.x == pytest.approx(12.125)

    mse = next(record for record in result.residue_records if record.identity.residue_name == "MSE")
    assert mse.identity.is_standard_amino_acid is False
    assert mse.identity.non_standard_label == "modified_amino_acid"

    roles = {compound.residue_name: compound.role for compound in result.summary.hetero_compounds}
    assert roles["ATP"] == "ligand"
    assert roles["HOH"] == "water"
    assert roles["MG"] == "ion"


def test_valid_mmcif_is_parsed_through_job_manifest(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    artifact = save_structure_fixture(manager, "job-1", "valid_structure.cif")

    result = StructureParser(manager).parse_structure("job-1", artifact)

    assert result.summary.metadata.structure_id == "VALID"
    assert result.summary.metadata.file_format == "mmcif"
    assert [chain.sequence for chain in result.summary.chains] == ["A"]
    assert result.summary.hetero_compounds[0].role == "water"


def test_insertion_code_survives_detailed_residue_records(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    artifact = save_structure_fixture(manager, "job-1", "valid_structure.pdb")

    result = StructureParser(manager).parse_structure("job-1", artifact)

    record = next(
        item
        for item in result.residue_records
        if item.identity.residue_name == "ASP" and item.identity.residue_number == 133
    )
    assert record.identity.insertion_code == "A"
    assert record.original_numbering == "133A"


def test_heavy_atoms_c_alpha_and_centroid_are_preserved(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    artifact = save_structure_fixture(manager, "job-1", "valid_structure.pdb")

    result = StructureParser(manager).parse_structure("job-1", artifact)

    record = next(
        item
        for item in result.residue_records
        if item.identity.residue_name == "ALA" and item.identity.residue_number == 85
    )
    assert len(record.heavy_atom_coordinates) == 4
    assert record.ca_coordinate is not None
    assert record.ca_coordinate.atom_name == "CA"
    assert record.centroid_coordinate is not None
    assert record.centroid_coordinate.x == pytest.approx(12.125)


def test_warnings_cover_altloc_missing_ca_nonstandard_blank_chain_and_unsupported_record(
    tmp_path: Path,
) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    artifact = save_structure_fixture(manager, "job-1", "valid_structure.pdb")

    result = StructureParser(manager).parse_structure("job-1", artifact)

    codes = {warning.code for warning in result.warnings}
    assert "multiple_models" in codes
    assert "alternate_location" in codes
    assert "missing_c_alpha" in codes
    assert "incomplete_residue" in codes
    assert "non_standard_residue" in codes
    assert "blank_chain_id" in codes
    assert "unsupported_record" in codes


def test_no_protein_structure_is_rejected(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    artifact = save_structure_fixture(manager, "job-1", "no_protein.pdb")

    with pytest.raises(SchemaValidationError, match="no protein residues"):
        StructureParser(manager).parse_structure("job-1", artifact)


def test_malformed_structure_coordinates_are_rejected(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    artifact = save_structure_fixture(manager, "job-1", "malformed_structure.pdb")

    with pytest.raises(SchemaValidationError, match="malformed PDB coordinate"):
        StructureParser(manager).parse_structure("job-1", artifact)


def test_artifact_must_resolve_through_manifest(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    missing_artifact = FileArtifact(
        path=Path("input") / "missing.pdb",
        artifact_type="pdb",
        provenance="test",
        artifact_id="input:missing.pdb",
    )

    with pytest.raises(InputValidationError, match="not present in the job manifest"):
        StructureParser(manager).parse_structure("job-1", missing_artifact)


def test_duplicate_residue_identifier_warning(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.create_job("job-1")
    artifact = save_structure_fixture(manager, "job-1", "duplicate_residue.pdb")

    result = StructureParser(manager).parse_structure("job-1", artifact)

    assert any(warning.code == "duplicate_residue_identifier" for warning in result.warnings)
