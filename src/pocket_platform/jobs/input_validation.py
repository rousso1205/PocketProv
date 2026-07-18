"""Validation of local user input files before scientific processing.

This module checks only file identity, safety, and configured size limits. It
does not parse structures, extract literature, or infer biological meaning.
"""

from __future__ import annotations

from pathlib import PureWindowsPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from pocket_platform.config import FileInputSettings
from pocket_platform.exceptions import (
    InvalidFileSignatureError,
    InvalidInputTypeError,
    OversizedInputError,
    UnsafeFilenameError,
)

InputFileType = Literal["pdf", "pdb", "mmcif"]


class ValidatedInputFile(BaseModel):
    """Safe, typed input bytes accepted for a local analysis job."""

    model_config = ConfigDict(frozen=True)

    original_filename: str
    safe_filename: str
    input_type: InputFileType
    extension: str
    size_bytes: int = Field(ge=1)
    content: bytes = Field(repr=False)


def validate_uploaded_file(
    filename: str,
    content: bytes,
    settings: FileInputSettings,
) -> ValidatedInputFile:
    """Validate uploaded literature or structure bytes against the job contract."""

    safe_filename = validate_safe_filename(filename)
    if not content:
        raise InvalidInputTypeError("input file is empty")

    extension = _normalized_extension(safe_filename)
    input_type = _input_type_from_extension(extension, settings)
    _validate_size(content, input_type, settings)
    _validate_signature(content, input_type)

    return ValidatedInputFile(
        original_filename=filename,
        safe_filename=safe_filename,
        input_type=input_type,
        extension=extension,
        size_bytes=len(content),
        content=content,
    )


def validate_safe_filename(filename: str) -> str:
    """Return a basename-only filename or raise for traversal/injection attempts."""

    if not filename or filename.strip() != filename:
        raise UnsafeFilenameError("filename must be non-empty and cannot have surrounding spaces")
    if "\x00" in filename:
        raise UnsafeFilenameError("filename cannot contain null bytes")
    if "/" in filename or "\\" in filename:
        raise UnsafeFilenameError("filename cannot contain path separators")

    windows_path = PureWindowsPath(filename)
    if windows_path.is_absolute() or windows_path.drive:
        raise UnsafeFilenameError("filename cannot be absolute or include a drive")
    if windows_path.name != filename:
        raise UnsafeFilenameError("filename must be a single basename")

    stem = windows_path.stem
    suffix = windows_path.suffix
    if filename in {".", ".."} or stem in {"", ".", ".."} or not suffix:
        raise UnsafeFilenameError("filename must include a safe basename and extension")
    if ".." in windows_path.parts:
        raise UnsafeFilenameError("filename cannot contain parent-directory references")
    return filename


def _normalized_extension(filename: str) -> str:
    return PureWindowsPath(filename).suffix.lower()


def _input_type_from_extension(
    extension: str,
    settings: FileInputSettings,
) -> InputFileType:
    pdf_extensions = {item.lower() for item in settings.allowed_pdf_extensions}
    structure_extensions = {item.lower() for item in settings.allowed_structure_extensions}

    if extension in pdf_extensions:
        return "pdf"
    if extension == ".pdb" and extension in structure_extensions:
        return "pdb"
    if extension in {".cif", ".mmcif"} and extension in structure_extensions:
        return "mmcif"
    raise InvalidInputTypeError(f"unsupported file extension: {extension}")


def _validate_size(
    content: bytes,
    input_type: InputFileType,
    settings: FileInputSettings,
) -> None:
    size_limit_mb = (
        settings.maximum_pdf_size_mb
        if input_type == "pdf"
        else settings.maximum_structure_size_mb
    )
    maximum_bytes = size_limit_mb * 1024 * 1024
    if len(content) > maximum_bytes:
        raise OversizedInputError(
            f"{input_type} input is {len(content)} bytes, exceeding {maximum_bytes} bytes"
        )


def _validate_signature(content: bytes, input_type: InputFileType) -> None:
    if input_type == "pdf":
        if not content.startswith(b"%PDF-"):
            raise InvalidFileSignatureError("PDF input must start with %PDF-")
        return

    text_prefix = content[:4096].decode("utf-8", errors="ignore").lstrip()
    if input_type == "pdb":
        allowed_records = ("HEADER", "TITLE", "REMARK", "MODEL", "ATOM", "HETATM", "CRYST1")
        if not text_prefix.startswith(allowed_records):
            raise InvalidFileSignatureError("PDB input does not start with a recognized PDB record")
        return

    if not text_prefix.startswith("data_"):
        raise InvalidFileSignatureError("mmCIF input must start with a data_ block")
