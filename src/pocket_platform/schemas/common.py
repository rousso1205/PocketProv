"""Common auditable scientific data models."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

Confidence = Annotated[float, Field(ge=0.0, le=1.0)]


class ResidueIdentity(BaseModel):
    """Residue identity as stated or mapped, including insertion-code support."""

    residue_name: str = Field(min_length=1, description="Residue name or code.")
    residue_number: int
    chain_id: str | None = None
    insertion_code: str | None = Field(default=None, max_length=4)
    is_standard_amino_acid: bool = True
    non_standard_label: str | None = None

    @model_validator(mode="after")
    def non_standard_residues_must_be_marked(self) -> ResidueIdentity:
        """Require an explicit label for non-standard amino acids."""

        if not self.is_standard_amino_acid and not self.non_standard_label:
            msg = "non_standard_label is required when is_standard_amino_acid is false"
            raise ValueError(msg)
        return self


class AtomCoordinate(BaseModel):
    """Cartesian atom coordinate in angstrom units."""

    x: float
    y: float
    z: float
    element: str | None = None
    atom_name: str | None = None


class EvidenceSpan(BaseModel):
    """Text span supporting a scientific claim."""

    text: str = Field(min_length=1)
    source_id: str
    section_title: str | None = None
    start_char: int | None = Field(default=None, ge=0)
    end_char: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def end_must_follow_start(self) -> EvidenceSpan:
        """Validate span order when offsets are available."""

        if (
            self.start_char is not None
            and self.end_char is not None
            and self.end_char < self.start_char
        ):
            msg = "end_char must be greater than or equal to start_char"
            raise ValueError(msg)
        return self


class WarningRecord(BaseModel):
    """Human-review warning emitted by a module."""

    code: str
    message: str
    severity: Literal["info", "warning", "error"] = "warning"
    related_id: str | None = None


class FileArtifact(BaseModel):
    """Generated or consumed file with provenance.

    `artifact_id` is the stable key used by source-artifact references such as
    `source_artifact_id`. Reports must provide a manifest containing referenced
    IDs rather than leaving source references as unresolved strings.
    """

    path: Path
    artifact_type: str
    provenance: str = Field(min_length=1)
    artifact_id: str | None = None
    sha256: str | None = None
    generated_by: str | None = None
