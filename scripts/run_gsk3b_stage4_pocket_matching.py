"""Run Stage 4 GSK3B Fpocket parsing and literature-pocket matching validation."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pydantic import BaseModel, Field, ValidationError  # noqa: E402

from pocket_platform.config import AppSettings  # noqa: E402
from pocket_platform.exceptions import (  # noqa: E402
    ArtifactWriteError,
    FpocketMissingOutputError,
    MalformedFpocketOutputError,
    PocketPlatformError,
    SchemaValidationError,
)
from pocket_platform.fpocket.parser import FpocketParseResult, parse_fpocket_output  # noqa: E402
from pocket_platform.jobs.artifacts import (  # noqa: E402
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
)
from pocket_platform.jobs.manager import JobManager  # noqa: E402
from pocket_platform.matching.pocket_matcher import (  # noqa: E402
    CandidatePocketMatchAudit,
    PocketMatcher,
)
from pocket_platform.schemas.common import FileArtifact  # noqa: E402
from pocket_platform.schemas.literature import LiteratureRefinementResult  # noqa: E402
from pocket_platform.schemas.mapping import MappingResult, ResolvedResidueMapping  # noqa: E402
from pocket_platform.structure.parser import StructureParser, StructureParseResult  # noqa: E402

DEFAULT_STRUCTURE_PATH = Path("data/validation/gsk3b/input/6AE3.pdb")
DEFAULT_FPOCKET_OUTPUT_DIR = Path("data/validation/gsk3b/input/6AE3_out")
DEFAULT_STAGE2_REFINED_REPORT = Path(
    "data/validation/gsk3b/reports/stage2/refined_literature_pockets.json"
)
DEFAULT_STAGE3_MAPPED_REPORT = Path("data/validation/gsk3b/reports/stage3/mapped_residues.json")
DEFAULT_REPORT_DIR = Path("data/validation/gsk3b/reports/stage4")
PRIMARY_BENCHMARK_RESIDUES = (
    "ASN64",
    "LYS85",
    "VAL110",
    "ASP133",
    "VAL135",
    "LEU188",
    "CYS199",
    "GLY262",
)
CONTEXTUAL_RESIDUES = ("SER261",)


class Stage4ValidationError(PocketPlatformError):
    """Typed Stage 4 validation failure with a stable category."""

    def __init__(self, failure_kind: str, message: str) -> None:
        self.failure_kind = failure_kind
        super().__init__(f"{failure_kind}: {message}")


class UniqueResidueRecord(BaseModel):
    """Unique biological residue with all mapped chain-specific candidates."""

    residue_key: str
    residue_name: str
    residue_number: int
    insertion_code: str | None = None
    chain_id: str | None = None
    mention_ids: list[str] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)


class Stage4CandidateMetrics(BaseModel):
    """Validation-only candidate metrics that do not change locked schemas."""

    candidate_id: str
    literature_mention_recall: float
    unique_literature_residue_recall: float
    primary_benchmark_recall: float
    candidate_residue_precision: float | None = None
    jaccard_similarity: float | None = None
    mean_contact_distance_angstrom: float | None = None
    median_contact_distance_angstrom: float | None = None
    maximum_contact_distance_angstrom: float | None = None
    mapping_quality: float
    evidence_completeness: float
    matched_chain_count: int
    matched_chains: list[str] = Field(default_factory=list)
    matched_mention_ids: list[str] = Field(default_factory=list)
    matched_unique_residue_identities: list[str] = Field(default_factory=list)
    unmatched_unique_literature_residues: list[str] = Field(default_factory=list)
    matched_primary_benchmark_residues: list[str] = Field(default_factory=list)
    matched_contextual_residues: list[str] = Field(default_factory=list)
    equivalent_chain_ambiguity: bool
    monomeric_or_multichain: str
    accepted_by_locked_matcher: bool
    rejection_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)


class Stage4Metrics(BaseModel):
    """Top-level Stage 4 validation metrics."""

    technical_execution_passed: bool = False
    scientific_validation_passed: bool = False
    stage_passed: bool = False
    parsed_fpocket_candidate_count: int = 0
    literature_mention_count: int = 0
    unique_literature_residue_count: int = 0
    mapped_chain_specific_residue_count: int = 0
    candidates_with_at_least_one_contact: int = 0
    best_candidate_ids: list[str] = Field(default_factory=list)
    best_unique_residue_recall: float = 0.0
    best_primary_benchmark_recall: float = 0.0
    best_candidate_precision: float | None = None
    best_jaccard_similarity: float | None = None
    failed_scientific_checks: list[str] = Field(default_factory=list)


class Stage4ValidationResult(BaseModel):
    """User-facing Stage 4 validation outputs."""

    job_id: str
    stage_passed: bool
    report_directory: Path
    outputs: dict[str, Path] = Field(default_factory=dict)
    metrics: Stage4Metrics


def run_stage4_gsk3b_pocket_matching(
    *,
    structure_path: Path = DEFAULT_STRUCTURE_PATH,
    fpocket_output_directory: Path = DEFAULT_FPOCKET_OUTPUT_DIR,
    refined_literature_path: Path = DEFAULT_STAGE2_REFINED_REPORT,
    mapped_residues_path: Path = DEFAULT_STAGE3_MAPPED_REPORT,
    report_directory: Path = DEFAULT_REPORT_DIR,
    settings: AppSettings | None = None,
) -> Stage4ValidationResult:
    """Parse real Fpocket output and match literature-mapped residues to candidates."""

    resolved_settings = settings or AppSettings()
    manager = JobManager(resolved_settings)
    workspace = manager.create_job()
    report_directory.mkdir(parents=True, exist_ok=True)
    try:
        refined = _load_refined_literature(refined_literature_path)
        mapping = _load_stage3_mapping(mapped_residues_path)
        structure = _parse_structure(
            manager=manager,
            job_id=workspace.job_id,
            structure_path=structure_path,
        )
        staged_fpocket, output_artifact = _stage_fpocket_output(
            source_directory=fpocket_output_directory,
            job_directory=workspace.job_directory,
        )
        fpocket = parse_fpocket_output(
            output_directory=staged_fpocket,
            job_directory=workspace.job_directory,
            output_directory_artifact=output_artifact,
        )
        if not fpocket.candidates:
            raise Stage4ValidationError("no_candidate_pockets", "no Fpocket candidates parsed")
        outputs = _write_stage4_outputs(
            report_directory=report_directory,
            refined=refined,
            mapping=mapping,
            structure=structure,
            fpocket=fpocket,
            settings=resolved_settings,
        )
        metrics = Stage4Metrics.model_validate_json(
            outputs["stage4_metrics"].read_text(encoding="utf-8")
        )
        return Stage4ValidationResult(
            job_id=workspace.job_id,
            stage_passed=metrics.stage_passed,
            report_directory=report_directory,
            outputs=outputs,
            metrics=metrics,
        )
    except Stage4ValidationError:
        raise
    except (OSError, ValidationError, SchemaValidationError) as error:
        raise Stage4ValidationError("stage4_input_or_parse_failure", str(error)) from error
    except (FpocketMissingOutputError, MalformedFpocketOutputError) as error:
        raise Stage4ValidationError("fpocket_parse_failure", str(error)) from error
    except ArtifactWriteError as error:
        raise Stage4ValidationError("artifact_write_failure", str(error)) from error


def _load_refined_literature(path: Path) -> LiteratureRefinementResult:
    if not path.exists():
        raise Stage4ValidationError("missing_stage2_input", "Stage 2 refined report is missing")
    try:
        return LiteratureRefinementResult.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as error:
        raise Stage4ValidationError("invalid_stage2_input", str(error)) from error


def _load_stage3_mapping(path: Path) -> MappingResult:
    if not path.exists():
        raise Stage4ValidationError("missing_stage3_input", "Stage 3 mapped residues are missing")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return MappingResult.model_validate(payload["mapping_result"])
    except (KeyError, json.JSONDecodeError, ValidationError) as error:
        raise Stage4ValidationError("invalid_stage3_input", str(error)) from error


def _parse_structure(
    *,
    manager: JobManager,
    job_id: str,
    structure_path: Path,
) -> StructureParseResult:
    structure_artifact = manager.save_input_file(
        job_id,
        structure_path.name,
        structure_path.read_bytes(),
        provenance="GSK3B Stage 4 validation structure input",
    )
    return StructureParser(manager).parse_structure(job_id, structure_artifact)


def _stage_fpocket_output(
    *,
    source_directory: Path,
    job_directory: Path,
) -> tuple[Path, FileArtifact]:
    if not source_directory.exists() or not source_directory.is_dir():
        raise Stage4ValidationError("missing_fpocket_directory", "Fpocket output directory missing")
    info_files = sorted(source_directory.glob("*_info.txt"))
    pockets_directory = source_directory / "pockets"
    if not info_files:
        raise Stage4ValidationError("missing_info_file", "Fpocket info file is missing")
    if not pockets_directory.exists():
        raise Stage4ValidationError(
            "missing_fpocket_directory",
            "Fpocket pockets directory missing",
        )
    staged_directory = job_directory / "fpocket" / source_directory.name
    staged_directory.mkdir(parents=True, exist_ok=True)
    for info_file in info_files:
        shutil.copy2(info_file, staged_directory / info_file.name)
    for source_file in sorted(pockets_directory.glob("pocket*_*.*")):
        shutil.copy2(source_file, staged_directory / source_file.name)
    output_artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=staged_directory,
        artifact_type="fpocket_output_directory",
        provenance="GSK3B Stage 4 staged Fpocket output",
        artifact_id="fpocket:stage4:output_directory",
        generated_by="scripts.run_gsk3b_stage4_pocket_matching",
    )
    add_artifact_to_manifest(job_directory, output_artifact)
    return staged_directory, output_artifact


def _write_stage4_outputs(
    *,
    report_directory: Path,
    refined: LiteratureRefinementResult,
    mapping: MappingResult,
    structure: StructureParseResult,
    fpocket: FpocketParseResult,
    settings: AppSettings,
) -> dict[str, Path]:
    if not refined.literature_pockets:
        raise Stage4ValidationError("invalid_stage2_input", "no literature pockets available")
    unique_records = _unique_residue_consolidation(mapping.residue_mappings)
    audits = _match_all_candidates(
        literature=refined,
        mapping=mapping,
        structure=structure,
        fpocket=fpocket,
        settings=settings,
    )
    candidate_metrics = [
        _candidate_metrics(
            audit=audit,
            unique_records=unique_records,
            literature_mention_count=len(refined.accepted_mentions),
        )
        for audit in audits
    ]
    candidate_metrics = sorted(
        candidate_metrics,
        key=lambda item: (
            -item.primary_benchmark_recall,
            -item.unique_literature_residue_recall,
            -(item.candidate_residue_precision or 0.0),
            item.candidate_id,
        ),
    )
    metrics = _stage4_metrics(
        fpocket=fpocket,
        refined=refined,
        unique_records=unique_records,
        candidate_metrics=candidate_metrics,
    )
    outputs = _expected_outputs(report_directory)
    _write_json(outputs["fpocket_candidates"], _fpocket_payload(fpocket))
    _write_json(
        outputs["pocket_match_results"],
        {
            "candidate_metrics": [item.model_dump(mode="json") for item in candidate_metrics],
            "locked_match_results": [
                audit.match_result.model_dump(mode="json") for audit in audits
            ],
        },
    )
    _write_match_table(outputs["pocket_match_table"], candidate_metrics)
    _write_json(
        outputs["unique_residue_consolidation"],
        [item.model_dump(mode="json") for item in unique_records],
    )
    _write_json(outputs["stage4_metrics"], metrics.model_dump(mode="json"))
    atomic_write_bytes(
        outputs["summary"],
        _summary(metrics=metrics, candidate_metrics=candidate_metrics, fpocket=fpocket).encode(
            "utf-8"
        ),
    )
    return outputs


def _match_all_candidates(
    *,
    literature: LiteratureRefinementResult,
    mapping: MappingResult,
    structure: StructureParseResult,
    fpocket: FpocketParseResult,
    settings: AppSettings,
) -> list[CandidatePocketMatchAudit]:
    pocket = literature.literature_pockets[0]
    matcher = PocketMatcher(settings.pocket_matching)
    result = matcher.match(
        literature_pocket=pocket,
        residue_mappings=mapping.residue_mappings,
        structure=structure,
        fpocket_candidates=fpocket.candidates,
    )
    return sorted(
        [*result.accepted_candidates, *result.rejected_candidates],
        key=lambda audit: audit.match_result.fpocket_candidate.candidate_id,
    )


def _unique_residue_consolidation(
    residue_mappings: list[ResolvedResidueMapping],
) -> list[UniqueResidueRecord]:
    records: dict[tuple[str, int, str | None, str | None], UniqueResidueRecord] = {}
    for resolved in residue_mappings:
        for candidate in resolved.candidates:
            residue = candidate.mapped_residue
            key = (
                residue.residue_name,
                residue.residue_number,
                residue.insertion_code,
                residue.chain_id,
            )
            residue_key = _residue_label(
                residue.residue_name,
                residue.residue_number,
                residue.insertion_code,
            )
            record = records.setdefault(
                key,
                UniqueResidueRecord(
                    residue_key=f"{residue.chain_id or ''}:{residue_key}",
                    residue_name=residue.residue_name,
                    residue_number=residue.residue_number,
                    insertion_code=residue.insertion_code,
                    chain_id=residue.chain_id,
                ),
            )
            if resolved.source_mention.mention_id not in record.mention_ids:
                record.mention_ids.append(resolved.source_mention.mention_id)
                record.evidence.append(resolved.source_mention.evidence.model_dump(mode="json"))
    return sorted(
        records.values(),
        key=lambda item: (
            item.chain_id or "",
            item.residue_number,
            item.insertion_code or "",
            item.residue_name,
        ),
    )


def _candidate_metrics(
    *,
    audit: CandidatePocketMatchAudit,
    unique_records: list[UniqueResidueRecord],
    literature_mention_count: int,
) -> Stage4CandidateMetrics:
    matched_audits = [item for item in audit.residue_audits if item.is_match]
    matched_mentions = sorted({item.source_mention_id for item in matched_audits})
    matched_unique = sorted(
        {
            _residue_label(
                item.contact.residue.residue_name,
                item.contact.residue.residue_number,
                item.contact.residue.insertion_code,
            )
            for item in matched_audits
        }
    )
    all_unique = sorted(
        {
            _residue_label(item.residue_name, item.residue_number, item.insertion_code)
            for item in unique_records
        }
    )
    denominator = len(all_unique)
    matched_primary = sorted(set(matched_unique) & set(PRIMARY_BENCHMARK_RESIDUES))
    matched_contextual = sorted(set(matched_unique) & set(CONTEXTUAL_RESIDUES))
    chains = sorted({item.contact.residue.chain_id or "" for item in matched_audits})
    candidate = audit.match_result.fpocket_candidate
    return Stage4CandidateMetrics(
        candidate_id=candidate.candidate_id,
        literature_mention_recall=(
            len(matched_mentions) / literature_mention_count if literature_mention_count else 0.0
        ),
        unique_literature_residue_recall=(
            len(matched_unique) / denominator if denominator else 0.0
        ),
        primary_benchmark_recall=len(matched_primary) / len(PRIMARY_BENCHMARK_RESIDUES),
        candidate_residue_precision=audit.match_result.metrics.candidate_precision,
        jaccard_similarity=audit.match_result.metrics.jaccard_similarity,
        mean_contact_distance_angstrom=(
            audit.match_result.metrics.mean_residue_to_pocket_distance_angstrom
        ),
        median_contact_distance_angstrom=audit.median_residue_to_pocket_distance_angstrom,
        maximum_contact_distance_angstrom=audit.maximum_residue_to_pocket_distance_angstrom,
        mapping_quality=audit.mapping_quality,
        evidence_completeness=audit.evidence_completeness,
        matched_chain_count=len(chains),
        matched_chains=chains,
        matched_mention_ids=matched_mentions,
        matched_unique_residue_identities=matched_unique,
        unmatched_unique_literature_residues=sorted(set(all_unique) - set(matched_unique)),
        matched_primary_benchmark_residues=matched_primary,
        matched_contextual_residues=matched_contextual,
        equivalent_chain_ambiguity=len(chains) > 1,
        monomeric_or_multichain="multi-chain" if len(chains) > 1 else "monomeric",
        accepted_by_locked_matcher=audit.accepted,
        rejection_reason=audit.rejection_reason,
        warnings=[warning.code for warning in audit.match_result.warnings],
    )


def _stage4_metrics(
    *,
    fpocket: FpocketParseResult,
    refined: LiteratureRefinementResult,
    unique_records: list[UniqueResidueRecord],
    candidate_metrics: list[Stage4CandidateMetrics],
) -> Stage4Metrics:
    contacted = [item for item in candidate_metrics if item.matched_unique_residue_identities]
    best_recall = max(
        (item.primary_benchmark_recall for item in candidate_metrics),
        default=0.0,
    )
    best = [
        item for item in candidate_metrics if item.primary_benchmark_recall == best_recall
    ]
    failed = _scientific_failures(
        fpocket=fpocket,
        refined=refined,
        candidate_metrics=candidate_metrics,
        best_recall=best_recall,
    )
    return Stage4Metrics(
        technical_execution_passed=True,
        scientific_validation_passed=not failed,
        stage_passed=not failed,
        parsed_fpocket_candidate_count=len(fpocket.candidates),
        literature_mention_count=len(refined.accepted_mentions),
        unique_literature_residue_count=len(
            {
                _residue_label(
                    mention.residue.residue_name,
                    mention.residue.residue_number,
                    mention.residue.insertion_code,
                )
                for mention in refined.accepted_mentions
            }
        ),
        mapped_chain_specific_residue_count=len(unique_records),
        candidates_with_at_least_one_contact=len(contacted),
        best_candidate_ids=sorted(item.candidate_id for item in best),
        best_unique_residue_recall=max(
            (item.unique_literature_residue_recall for item in candidate_metrics),
            default=0.0,
        ),
        best_primary_benchmark_recall=best_recall,
        best_candidate_precision=(
            max((item.candidate_residue_precision or 0.0 for item in best), default=None)
            if best
            else None
        ),
        best_jaccard_similarity=(
            max((item.jaccard_similarity or 0.0 for item in best), default=None)
            if best
            else None
        ),
        failed_scientific_checks=failed,
    )


def _scientific_failures(
    *,
    fpocket: FpocketParseResult,
    refined: LiteratureRefinementResult,
    candidate_metrics: list[Stage4CandidateMetrics],
    best_recall: float,
) -> list[str]:
    failures: list[str] = []
    if not fpocket.candidates:
        failures.append("no_candidate_pockets")
    if not any(item.matched_unique_residue_identities for item in candidate_metrics):
        failures.append("no_residue_contacts")
    if best_recall < 0.75:
        failures.append("best_primary_benchmark_recall_below_0.75")
    comparison_like = {"GLU64", "PHE162"}
    accepted = {
        _residue_label(
            mention.residue.residue_name,
            mention.residue.residue_number,
            mention.residue.insertion_code,
        )
        for mention in refined.accepted_mentions
    }
    if accepted & comparison_like:
        failures.append("comparison_target_residue_introduced")
    if _mention_recall_inflated(candidate_metrics):
        failures.append("repeated_literature_mentions_inflate_recall")
    return failures


def _mention_recall_inflated(candidate_metrics: list[Stage4CandidateMetrics]) -> bool:
    return any(
        item.literature_mention_recall > item.unique_literature_residue_recall
        and item.unique_literature_residue_recall == 0.0
        for item in candidate_metrics
    )


def _fpocket_payload(fpocket: FpocketParseResult) -> dict[str, Any]:
    return {
        "candidate_count": len(fpocket.candidates),
        "candidates": [candidate.model_dump(mode="json") for candidate in fpocket.candidates],
        "source_files": [artifact.model_dump(mode="json") for artifact in fpocket.source_files],
        "warnings": [warning.model_dump(mode="json") for warning in fpocket.warnings],
    }


def _write_match_table(path: Path, candidate_metrics: list[Stage4CandidateMetrics]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    fieldnames = [
        "candidate_id",
        "primary_benchmark_recall",
        "unique_literature_residue_recall",
        "literature_mention_recall",
        "candidate_residue_precision",
        "jaccard_similarity",
        "matched_chains",
        "matched_unique_residue_identities",
        "rejection_reason",
    ]
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for item in candidate_metrics:
            row = item.model_dump(mode="json")
            row["matched_chains"] = ";".join(item.matched_chains)
            row["matched_unique_residue_identities"] = ";".join(
                item.matched_unique_residue_identities
            )
            writer.writerow({name: row.get(name) for name in fieldnames})
    temporary.replace(path)


def _summary(
    *,
    metrics: Stage4Metrics,
    candidate_metrics: list[Stage4CandidateMetrics],
    fpocket: FpocketParseResult,
) -> str:
    missing_descriptors = {
        candidate.candidate_id: candidate.descriptors.missing_descriptor_reasons
        for candidate in fpocket.candidates
        if candidate.descriptors.missing_descriptor_reasons
    }
    lines = [
        "# GSK3B Stage 4 Fpocket Pocket Matching",
        "",
        f"- Technical execution passed: {'yes' if metrics.technical_execution_passed else 'no'}",
        (
            "- Scientific validation passed: "
            f"{'yes' if metrics.scientific_validation_passed else 'no'}"
        ),
        f"- Stage 4 passed: {'yes' if metrics.stage_passed else 'no'}",
        f"- Parsed Fpocket candidate count: {metrics.parsed_fpocket_candidate_count}",
        f"- Literature mention count: {metrics.literature_mention_count}",
        f"- Unique literature residue count: {metrics.unique_literature_residue_count}",
        (
            "- Mapped chain-specific residue count: "
            f"{metrics.mapped_chain_specific_residue_count}"
        ),
        (
            "- Candidates with at least one contact: "
            f"{metrics.candidates_with_at_least_one_contact}"
        ),
        f"- Best candidate IDs: {', '.join(metrics.best_candidate_ids) or 'none'}",
        f"- Best unique-residue recall: {metrics.best_unique_residue_recall:.3f}",
        f"- Best primary benchmark recall: {metrics.best_primary_benchmark_recall:.3f}",
        f"- Best candidate precision: {_format_optional(metrics.best_candidate_precision)}",
        f"- Best Jaccard similarity: {_format_optional(metrics.best_jaccard_similarity)}",
        "",
        "## Top 10 Candidate Matches",
        *[_candidate_line(item) for item in candidate_metrics[:10]],
        "",
        "## Missing Descriptors",
        *(
            [
                f"- {candidate_id}: {', '.join(sorted(reasons))}"
                for candidate_id, reasons in sorted(missing_descriptors.items())
            ]
            or ["- None"]
        ),
        "",
        "## Failed Scientific Checks",
        *([f"- {item}" for item in metrics.failed_scientific_checks] or ["- None"]),
        "",
        "No pocket merging, ranking, grid generation, ligand-coordinate validation, "
        "visualization, Streamlit, GROBID, or Ollama execution occurred.",
    ]
    return "\n".join(lines) + "\n"


def _candidate_line(item: Stage4CandidateMetrics) -> str:
    return (
        f"- {item.candidate_id}: primary_recall={item.primary_benchmark_recall:.3f}; "
        f"unique_recall={item.unique_literature_residue_recall:.3f}; "
        f"precision={_format_optional(item.candidate_residue_precision)}; "
        f"jaccard={_format_optional(item.jaccard_similarity)}; "
        f"chains={', '.join(item.matched_chains) or 'none'}; "
        f"matched={', '.join(item.matched_unique_residue_identities) or 'none'}"
    )


def _format_optional(value: float | None) -> str:
    return "missing" if value is None else f"{value:.3f}"


def _residue_label(
    residue_name: str,
    residue_number: int,
    insertion_code: str | None,
) -> str:
    return f"{residue_name.upper()}{residue_number}{insertion_code or ''}"


def _write_json(path: Path, payload: object) -> None:
    atomic_write_bytes(
        path,
        json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"),
    )


def _expected_outputs(report_directory: Path) -> dict[str, Path]:
    return {
        "fpocket_candidates": report_directory / "fpocket_candidates.json",
        "pocket_match_results": report_directory / "pocket_match_results.json",
        "pocket_match_table": report_directory / "pocket_match_table.csv",
        "unique_residue_consolidation": report_directory / "unique_residue_consolidation.json",
        "stage4_metrics": report_directory / "stage4_metrics.json",
        "summary": report_directory / "stage4_summary.md",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structure", type=Path, default=DEFAULT_STRUCTURE_PATH)
    parser.add_argument("--fpocket-output", type=Path, default=DEFAULT_FPOCKET_OUTPUT_DIR)
    parser.add_argument("--refined-literature", type=Path, default=DEFAULT_STAGE2_REFINED_REPORT)
    parser.add_argument("--mapped-residues", type=Path, default=DEFAULT_STAGE3_MAPPED_REPORT)
    parser.add_argument("--report-directory", type=Path, default=DEFAULT_REPORT_DIR)
    args = parser.parse_args()
    result = run_stage4_gsk3b_pocket_matching(
        structure_path=args.structure,
        fpocket_output_directory=args.fpocket_output,
        refined_literature_path=args.refined_literature,
        mapped_residues_path=args.mapped_residues,
        report_directory=args.report_directory,
    )
    print(f"Stage 4 pocket-matching job: {result.job_id}")
    print(f"Summary: {(result.report_directory / 'stage4_summary.md').as_posix()}")
    print(f"Stage 4 passed: {'yes' if result.stage_passed else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
