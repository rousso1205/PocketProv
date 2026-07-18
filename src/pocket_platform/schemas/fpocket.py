"""Schemas for real Fpocket geometric output."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, ResidueIdentity


class AlphaSphere(BaseModel):
    """Fpocket alpha sphere representing local cavity geometry."""

    sphere_id: str
    center: AtomCoordinate
    radius_angstrom: float = Field(gt=0.0)
    contacted_residues: list[ResidueIdentity] = Field(default_factory=list)


class FpocketDescriptorSet(BaseModel):
    """Optional descriptors parsed from Fpocket output; missing metrics remain None."""

    score: float | None = None
    druggability_score: float | None = None
    volume: float | None = Field(default=None, ge=0.0)
    alpha_sphere_count: int | None = Field(default=None, ge=0)
    mean_alpha_sphere_radius: float | None = Field(default=None, ge=0.0)
    score_label: Literal["score_not_probability"] = "score_not_probability"
    descriptor_source_artifact_id: str | None = None
    missing_descriptor_reasons: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def missing_descriptors_should_have_reasons(self) -> FpocketDescriptorSet:
        """Require reasons for missing descriptors when a source artifact is unavailable."""

        descriptor_values = {
            "score": self.score,
            "druggability_score": self.druggability_score,
            "volume": self.volume,
            "alpha_sphere_count": self.alpha_sphere_count,
            "mean_alpha_sphere_radius": self.mean_alpha_sphere_radius,
        }
        missing = {name for name, value in descriptor_values.items() if value is None}
        missing_without_reasons = missing - self.missing_descriptor_reasons.keys()
        if self.descriptor_source_artifact_id is None and missing_without_reasons:
            msg = (
                "missing descriptor values require missing_descriptor_reasons when "
                "descriptor_source_artifact_id is unavailable"
            )
            raise ValueError(msg)
        return self


class FpocketCandidate(BaseModel):
    """Geometric pocket candidate parsed from actual Fpocket files."""

    candidate_id: str
    descriptors: FpocketDescriptorSet
    residues: list[ResidueIdentity]
    alpha_spheres: list[AlphaSphere]
    pocket_atom_file: FileArtifact
    source_files: list[FileArtifact] = Field(default_factory=list)
    information_type: str = "predicted_geometry"


class FpocketRunResult(BaseModel):
    """Completed Fpocket run and parsed candidates."""

    command: list[str]
    return_code: int
    stdout_artifact: FileArtifact | None = None
    stderr_artifact: FileArtifact | None = None
    output_directory: FileArtifact
    candidates: list[FpocketCandidate] = Field(default_factory=list)
