"""Publication case-study configuration helpers.

These models describe isolated publication case-study inputs and output
locations. They are configuration-only records; they do not execute GROBID,
Stage 8, Fpocket, mapping, validation, or figure rendering.
"""

from __future__ import annotations

import json
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from pocket_platform.validation.stage8 import Stage8TargetConfig

GSK3B_8VME_CASE_STUDY_ID = "gsk3b-8vme"
GSK3B_8VME_ROOT = "data/publication/case_studies/gsk3b-8vme"


class PublicationCaseStudyConfig(BaseModel):
    """Configuration for one isolated publication case study.

    All persisted paths are repository-relative strings so the configuration can
    be committed or shared without embedding user-specific absolute paths.
    """

    case_study_id: str = Field(min_length=1)
    case_study_root: str = Field(min_length=1)
    requested_pdb: str = Field(min_length=1)
    input_directory: str = "input"
    stage8_output_directory: str = "stage8"
    validation_directory: str = "validation"
    figures_directory: str = "figures"
    structure_path: str = Field(min_length=1)
    literature_pdf_paths: list[str] = Field(min_length=1)
    literature_files: list[str] | None = None
    target_config: Stage8TargetConfig
    production_expected_residues_policy: Literal["not_configured"] = "not_configured"
    validation_metadata_policy: Literal["post_hoc_only"] = "post_hoc_only"
    frozen_benchmark_policy: Literal["do_not_modify"] = "do_not_modify"
    notes: list[str] = Field(default_factory=list)

    @field_validator(
        "case_study_root",
        "input_directory",
        "stage8_output_directory",
        "validation_directory",
        "figures_directory",
        "structure_path",
    )
    @classmethod
    def _path_must_be_relative(cls, value: str) -> str:
        return _validate_relative_path(value)

    @field_validator("literature_pdf_paths")
    @classmethod
    def _pdf_paths_must_be_relative(cls, value: list[str]) -> list[str]:
        return [_validate_relative_path(path) for path in value]

    @field_validator("literature_files")
    @classmethod
    def _literature_files_must_be_relative(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [_validate_relative_path(path) for path in value]

    @field_validator("requested_pdb")
    @classmethod
    def _requested_pdb_uppercase(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def _validate_case_study_contract(self) -> PublicationCaseStudyConfig:
        if self.case_study_id != self.target_config.target_id:
            raise ValueError("case_study_id must match target_config.target_id")
        if self.target_config.expected_residues:
            raise ValueError("publication case-study config must not set production residues")
        configured_literature = self.configured_literature_files()
        if len(set(configured_literature)) != len(configured_literature):
            raise ValueError("configured literature files must be unique")
        if not all(path.lower().endswith(".pdf") for path in configured_literature):
            raise ValueError("configured literature files must point to PDF placeholders")
        if not self.structure_path.lower().endswith((".pdb", ".cif", ".mmcif")):
            raise ValueError("structure_path must point to a structure placeholder")
        return self

    def to_json_text(self) -> str:
        """Serialize the configuration deterministically for persisted files."""

        return json.dumps(self.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"

    def configured_literature_files(self) -> list[str]:
        """Return the preferred arbitrary literature file list."""

        return self.literature_files or self.literature_pdf_paths


def gsk3b_8vme_case_study_config() -> PublicationCaseStudyConfig:
    """Return the isolated GSK3B/8VME publication case-study configuration."""

    literature_files = [
        "input/gsk3b_8vme_article1.pdf",
        "input/gsk3b_8vme_article2.pdf",
        "input/gsk3b_8vme_article3.pdf",
        "input/gsk3b_8vme_article4.pdf",
    ]
    return PublicationCaseStudyConfig(
        case_study_id=GSK3B_8VME_CASE_STUDY_ID,
        case_study_root=GSK3B_8VME_ROOT,
        requested_pdb="8VME",
        input_directory="input",
        stage8_output_directory="stage8",
        validation_directory="validation",
        figures_directory="figures",
        structure_path="input/8VME.pdb",
        literature_pdf_paths=literature_files,
        literature_files=literature_files,
        target_config=Stage8TargetConfig(
            target_id=GSK3B_8VME_CASE_STUDY_ID,
            target_name="Glycogen synthase kinase-3 beta",
            gene_symbol="GSK3B",
            uniprot_id="P49841",
            target_aliases=["GSK3B", "GSK-3 beta", "GSK3 beta"],
        ),
        notes=[
            "Isolated JBSD publication case-study configuration.",
            "8VME inputs must be supplied manually under input/ before Stage 8 is run.",
            "Known binding residues, if used, belong only in post-hoc validation metadata.",
            "Frozen Alzheimer's-8 benchmark outputs must not be modified by this case study.",
        ],
    )


def _validate_relative_path(value: str) -> str:
    stripped = value.strip().replace("\\", "/")
    if not stripped:
        raise ValueError("path value must be non-empty")
    if PureWindowsPath(stripped).is_absolute() or PurePosixPath(stripped).is_absolute():
        raise ValueError("path value must be relative")
    if ".." in PurePosixPath(stripped).parts:
        raise ValueError("path value must not traverse parent directories")
    return stripped
