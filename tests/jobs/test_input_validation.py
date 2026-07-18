from pathlib import Path

import pytest

from pocket_platform.config import FileInputSettings
from pocket_platform.exceptions import (
    InvalidFileSignatureError,
    InvalidInputTypeError,
    OversizedInputError,
    UnsafeFilenameError,
)
from pocket_platform.jobs.input_validation import validate_uploaded_file


def settings(tmp_path: Path, *, pdf_limit_mb: int = 1) -> FileInputSettings:
    return FileInputSettings(
        maximum_pdf_size_mb=pdf_limit_mb,
        maximum_structure_size_mb=1,
        job_root_directory=tmp_path / "data" / "jobs",
    )


def test_valid_pdf_input(tmp_path: Path) -> None:
    validated = validate_uploaded_file("paper.pdf", b"%PDF-1.7\nbody", settings(tmp_path))

    assert validated.input_type == "pdf"
    assert validated.safe_filename == "paper.pdf"


def test_valid_pdb_input(tmp_path: Path) -> None:
    content = b"HEADER    TEST STRUCTURE\nATOM      1  N   ALA A   1\n"

    validated = validate_uploaded_file("target.pdb", content, settings(tmp_path))

    assert validated.input_type == "pdb"


def test_valid_mmcif_input(tmp_path: Path) -> None:
    validated = validate_uploaded_file(
        "target.cif",
        b"data_test\n_entry.id TEST\n",
        settings(tmp_path),
    )

    assert validated.input_type == "mmcif"


def test_invalid_signature_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(InvalidFileSignatureError):
        validate_uploaded_file("paper.pdf", b"not a pdf", settings(tmp_path))


def test_wrong_extension_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(InvalidInputTypeError):
        validate_uploaded_file("notes.txt", b"%PDF-1.7\n", settings(tmp_path))


def test_oversized_input_is_rejected(tmp_path: Path) -> None:
    content = b"%PDF-" + (b"x" * (1024 * 1024))

    with pytest.raises(OversizedInputError):
        validate_uploaded_file("paper.pdf", content, settings(tmp_path, pdf_limit_mb=1))


def test_empty_input_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(InvalidInputTypeError):
        validate_uploaded_file("paper.pdf", b"", settings(tmp_path))


@pytest.mark.parametrize(
    "filename",
    ["..\\paper.pdf", "../paper.pdf", "C:\\paper.pdf", "folder/paper.pdf"],
)
def test_path_traversal_or_absolute_filename_is_rejected(
    tmp_path: Path,
    filename: str,
) -> None:
    with pytest.raises(UnsafeFilenameError):
        validate_uploaded_file(filename, b"%PDF-1.7\n", settings(tmp_path))
