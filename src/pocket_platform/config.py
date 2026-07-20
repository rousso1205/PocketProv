"""Target-independent configuration for platform services and scientific thresholds."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

NonNegativeFloat = Annotated[float, Field(ge=0.0)]
PositiveFloat = Annotated[float, Field(gt=0.0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
PositiveInt = Annotated[int, Field(gt=0)]
UnitInterval = Annotated[float, Field(ge=0.0, le=1.0)]


class FileInputSettings(BaseModel):
    """Limits and directories for local structure and literature inputs."""

    maximum_pdf_size_mb: PositiveInt = Field(
        default=50,
        description="Maximum accepted size for each scientific PDF in megabytes.",
    )
    maximum_structure_size_mb: PositiveInt = Field(
        default=100,
        description="Maximum accepted size for one PDB or mmCIF structure file in megabytes.",
    )
    allowed_pdf_extensions: tuple[str, ...] = Field(
        default=(".pdf",),
        description="Allowed literature file extensions for version 1.",
    )
    allowed_structure_extensions: tuple[str, ...] = Field(
        default=(".pdb", ".cif", ".mmcif"),
        description="Allowed protein structure file extensions for version 1.",
    )
    job_root_directory: Path = Field(
        default=Path("runs"),
        description="Root directory for local per-job inputs, intermediates, and exports.",
    )


class GrobidSettings(BaseModel):
    """Connection settings for structured scientific PDF parsing with GROBID."""

    base_url: str = Field(
        default="http://localhost:8070",
        description="Base URL of the local GROBID service.",
    )
    connect_timeout_seconds: PositiveFloat = Field(
        default=5.0,
        description="Seconds allowed to establish a GROBID connection.",
    )
    read_timeout_seconds: PositiveFloat = Field(
        default=60.0,
        description="Seconds allowed for GROBID to parse and return structured text.",
    )
    retry_count: NonNegativeInt = Field(
        default=1,
        description="Number of retry attempts after transient GROBID failures.",
    )


class LLMSettings(BaseModel):
    """LLM request settings for relevance, extraction, and refinement stages."""

    provider_name: str = Field(
        default="openai",
        description="Configured LLM provider name; no secrets are stored here.",
    )
    base_url: str | None = Field(
        default=None,
        description="Optional provider base URL for local or compatible APIs.",
    )
    model_name: str = Field(
        default="gpt-4o-mini",
        description="Model used for literature relevance and residue extraction.",
    )
    timeout_seconds: PositiveFloat = Field(
        default=60.0,
        description="Seconds allowed for one LLM request.",
    )
    retry_count: NonNegativeInt = Field(
        default=1,
        description="Number of retry attempts after transient LLM failures.",
    )
    json_response_mode: bool = Field(
        default=True,
        description="Require structured JSON responses from compatible LLM providers.",
    )
    maximum_article_characters: PositiveInt = Field(
        default=200_000,
        description="Maximum structured article characters submitted to the LLM.",
    )


class FpocketSettings(BaseModel):
    """Execution settings for real Fpocket geometric pocket detection."""

    runner_mode: Literal["native", "docker"] = Field(
        default="native",
        description=(
            "Fpocket execution backend; native preserves the original local executable path."
        ),
    )
    executable_path: Path = Field(
        default=Path("fpocket"),
        description="Path to the Fpocket executable.",
    )
    docker_executable_path: Path = Field(
        default=Path("docker"),
        description="Path to the Docker CLI used only when runner_mode is docker.",
    )
    docker_image: str = Field(
        default="fpocket/fpocket:4.2.3",
        min_length=1,
        description=(
            "Locally available Fpocket Docker image tag; images are never pulled automatically."
        ),
    )
    docker_work_directory: str = Field(
        default="/workdir",
        description="Absolute Linux container work directory bind-mounted to the job staging area.",
    )
    timeout_seconds: PositiveFloat = Field(
        default=300.0,
        description="Seconds allowed for one Fpocket run.",
    )
    extra_arguments: tuple[str, ...] = Field(
        default=(),
        description="Additional target-independent Fpocket command arguments.",
    )
    retain_raw_output: bool = Field(
        default=True,
        description="Keep raw Fpocket files for audit and parser debugging.",
    )

    @model_validator(mode="after")
    def docker_work_directory_must_be_absolute_linux_path(self) -> FpocketSettings:
        """Require Docker container paths to be explicit Linux absolute paths."""

        if not self.docker_work_directory.startswith("/") or "\\" in self.docker_work_directory:
            msg = "docker_work_directory must be an absolute Linux path such as /workdir"
            raise ValueError(msg)
        return self


class SequenceMappingSettings(BaseModel):
    """Thresholds for residue-to-chain sequence correspondence."""

    minimum_sequence_identity: UnitInterval = Field(
        default=0.60,
        description="Minimum sequence identity required for a compatible structure chain.",
    )
    minimum_sequence_coverage: UnitInterval = Field(
        default=0.70,
        description="Minimum aligned coverage required before residue mapping is trusted.",
    )
    maximum_equivalent_chain_score_difference: UnitInterval = Field(
        default=0.05,
        description="Maximum score gap for chains to remain equivalent mapping candidates.",
    )


class SpatialClusteringSettings(BaseModel):
    """MeanShift clustering thresholds for mapped residue spatial resolution."""

    meanshift_bandwidth_angstrom: PositiveFloat = Field(
        default=8.0,
        description="MeanShift bandwidth used after residue-to-chain mapping.",
    )
    cluster_match_threshold: UnitInterval = Field(
        default=0.70,
        description="Minimum overlap for a spatial cluster to match a literature pocket.",
    )
    minimum_cluster_size: PositiveInt = Field(
        default=2,
        description="Minimum mapped residues required to form a spatial cluster.",
    )
    interface_chain_minimum_count: PositiveInt = Field(
        default=2,
        description="Minimum distinct chains required to label a cluster as an interface.",
    )


class PocketMatchingSettings(BaseModel):
    """Thresholds for matching mapped literature residues to Fpocket candidates."""

    residue_atom_contact_distance_angstrom: NonNegativeFloat = Field(
        default=4.0,
        description="Maximum atom-to-alpha-sphere distance considered residue contact.",
    )
    residue_contact_fraction: UnitInterval = Field(
        default=0.50,
        description="Minimum fraction of residue atoms contacting a pocket candidate.",
    )
    pocket_jaccard_threshold: UnitInterval = Field(
        default=0.50,
        description="Minimum Jaccard similarity for literature-to-Fpocket matching.",
    )
    maximum_residue_to_pocket_distance_angstrom: PositiveFloat = Field(
        default=12.0,
        description="Maximum mean distance from mapped residues to candidate geometry.",
    )


class PocketMergingSettings(BaseModel):
    """Thresholds controlling conservative merging of fragmented Fpocket pockets."""

    maximum_alpha_sphere_separation_angstrom: PositiveFloat = Field(
        default=6.0,
        description="Maximum separation between alpha spheres for adjacent fragments.",
    )
    minimum_residue_overlap: UnitInterval = Field(
        default=0.30,
        description="Minimum residue overlap required when considering a merge.",
    )
    maximum_merged_expansion_ratio: PositiveFloat = Field(
        default=2.0,
        description="Maximum allowed volume/grid expansion after merging fragments.",
    )
    require_same_literature_pocket: bool = Field(
        default=True,
        description="Require fragments to map to the same literature-defined pocket.",
    )


class GridSettings(BaseModel):
    """Thresholds for final alpha-sphere-derived grid generation and refinement."""

    grid_spacing_angstrom: PositiveFloat = Field(
        default=1.5,
        description="Spacing for the final pocket grid generated from Fpocket alpha spheres.",
    )
    convex_hull_enabled: bool = Field(
        default=True,
        description="Remove grid points outside the convex hull of pocket heavy atoms.",
    )
    van_der_waals_clash_filtering_enabled: bool = Field(
        default=True,
        description="Remove grid points that clash with protein atoms.",
    )
    clash_tolerance_angstrom: NonNegativeFloat = Field(
        default=0.0,
        description="Tolerance applied to van der Waals clash filtering.",
    )
    maximum_grid_points: PositiveInt = Field(
        default=250_000,
        description="Safety limit for generated pocket grid points.",
    )


class RankingSettings(BaseModel):
    """Weights for ranking scores; weights are not biological probabilities."""

    literature_recall_weight: NonNegativeFloat = Field(
        default=0.30,
        description="Contribution of literature residue recall to ranking score.",
    )
    candidate_precision_weight: NonNegativeFloat = Field(
        default=0.20,
        description="Contribution of candidate precision to ranking score.",
    )
    jaccard_similarity_weight: NonNegativeFloat = Field(
        default=0.20,
        description="Contribution of residue-set Jaccard similarity to ranking score.",
    )
    mapping_quality_weight: NonNegativeFloat = Field(
        default=0.10,
        description="Contribution of sequence/chain mapping confidence.",
    )
    evidence_completeness_weight: NonNegativeFloat = Field(
        default=0.10,
        description="Contribution of source evidence completeness.",
    )
    fpocket_score_weight: NonNegativeFloat = Field(
        default=0.05,
        description="Contribution of parsed Fpocket score when present.",
    )
    druggability_score_weight: NonNegativeFloat = Field(
        default=0.05,
        description="Contribution of parsed Fpocket druggability score when present.",
    )
    missing_descriptor_policy: Literal["leave_missing"] = Field(
        default="leave_missing",
        description="Missing Fpocket descriptors remain missing and receive no positive fallback.",
    )

    @model_validator(mode="after")
    def weights_must_sum_to_one(self) -> RankingSettings:
        """Ensure ranking weights form a complete configurable scoring mixture."""

        total = sum(self.weights().values())
        if abs(total - 1.0) > 1e-9:
            msg = f"ranking weights must sum to 1.0, got {total:.12g}"
            raise ValueError(msg)
        return self

    def weights(self) -> dict[str, float]:
        """Return the score weights keyed by scientific ranking term."""

        return {
            "literature_recall": self.literature_recall_weight,
            "candidate_precision": self.candidate_precision_weight,
            "jaccard_similarity": self.jaccard_similarity_weight,
            "mapping_quality": self.mapping_quality_weight,
            "evidence_completeness": self.evidence_completeness_weight,
            "fpocket_score": self.fpocket_score_weight,
            "druggability_score": self.druggability_score_weight,
        }


class AppSettings(BaseSettings):
    """Root settings loaded from defaults, environment variables, and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_nested_delimiter="__",
        env_prefix="POCKET_PLATFORM__",
        extra="ignore",
    )

    file_inputs: FileInputSettings = Field(default_factory=FileInputSettings)
    grobid: GrobidSettings = Field(default_factory=GrobidSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    fpocket: FpocketSettings = Field(default_factory=FpocketSettings)
    sequence_mapping: SequenceMappingSettings = Field(default_factory=SequenceMappingSettings)
    spatial_clustering: SpatialClusteringSettings = Field(default_factory=SpatialClusteringSettings)
    pocket_matching: PocketMatchingSettings = Field(default_factory=PocketMatchingSettings)
    pocket_merging: PocketMergingSettings = Field(default_factory=PocketMergingSettings)
    grid: GridSettings = Field(default_factory=GridSettings)
    ranking: RankingSettings = Field(default_factory=RankingSettings)
