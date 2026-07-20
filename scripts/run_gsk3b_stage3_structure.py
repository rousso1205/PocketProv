"""Run Stage 3 GSK3B structure validation and literature-residue mapping."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pydantic import BaseModel, Field, ValidationError  # noqa: E402

from pocket_platform.config import AppSettings  # noqa: E402
from pocket_platform.exceptions import PocketPlatformError, SchemaValidationError  # noqa: E402
from pocket_platform.jobs.artifacts import atomic_write_bytes  # noqa: E402
from pocket_platform.jobs.manager import JobManager  # noqa: E402
from pocket_platform.mapping.sequence_mapper import (  # noqa: E402
    SequenceMapper,
    SequenceMappingResult,
)
from pocket_platform.schemas.literature import LiteratureRefinementResult  # noqa: E402
from pocket_platform.structure.parser import StructureParser, StructureParseResult  # noqa: E402

DEFAULT_STRUCTURE_PATH = Path("data/validation/gsk3b/input/6AE3.pdb")
DEFAULT_STAGE2_REFINED_REPORT = Path(
    "data/validation/gsk3b/reports/stage2/refined_literature_pockets.json"
)
DEFAULT_REPORT_DIR = Path("data/validation/gsk3b/reports/stage3")
TARGET_NAME = "Glycogen synthase kinase-3 beta"
EXPECTED_STAGE3_RESIDUES = (
    "Asn64",
    "Lys85",
    "Val110",
    "Asp133",
    "Val135",
    "Leu188",
    "Cys199",
    "Gly262",
)


class Stage3ValidationError(PocketPlatformError):
    """Typed Stage 3 validation failure with a stable category."""

    def __init__(self, failure_kind: str, message: str) -> None:
        self.failure_kind = failure_kind
        super().__init__(f"{failure_kind}: {message}")


class Stage3MappingMetrics(BaseModel):
    """Structure-mapping metrics for Stage 3 validation."""

    literature_mention_count: int = 0
    unique_literature_residue_count: int = 0
    mapped_mention_count: int = 0
    mapped_unique_residue_count: int = 0
    unmatched_mention_count: int = 0
    ambiguous_mapping_count: int = 0
    mapping_completeness: float = 0.0
    unique_residue_mapping_completeness: float = 0.0
    ambiguity_fraction: float = 0.0
    chain_count: int = 0
    mapped_chain_ids: list[str] = Field(default_factory=list)


class Stage3ValidationResult(BaseModel):
    """User-facing Stage 3 validation outputs."""

    job_id: str
    stage_passed: bool
    report_directory: Path
    outputs: dict[str, Path] = Field(default_factory=dict)
    metrics: Stage3MappingMetrics


def run_stage3_gsk3b_structure_validation(
    *,
    structure_path: Path = DEFAULT_STRUCTURE_PATH,
    refined_literature_path: Path = DEFAULT_STAGE2_REFINED_REPORT,
    report_directory: Path = DEFAULT_REPORT_DIR,
    settings: AppSettings | None = None,
) -> Stage3ValidationResult:
    """Run real structure parsing and direct literature-to-PDB residue mapping."""

    resolved_settings = settings or AppSettings()
    manager = JobManager(resolved_settings)
    workspace = manager.create_job()
    structure_artifact = manager.save_input_file(
        workspace.job_id,
        structure_path.name,
        structure_path.read_bytes(),
        provenance="GSK3B Stage 3 validation structure input",
    )
    try:
        structure_result = StructureParser(manager).parse_structure(
            workspace.job_id,
            structure_artifact,
        )
        refined_literature = _load_refined_literature(refined_literature_path)
    except (OSError, ValidationError, SchemaValidationError) as error:
        raise Stage3ValidationError("stage3_input_or_parse_failure", str(error)) from error

    mapping_result = SequenceMapper(resolved_settings.sequence_mapping).map_residues(
        requested_target=refined_literature.requested_target,
        refined_mentions=refined_literature.accepted_mentions,
        structure=structure_result,
        target_sequence=None,
        target_sequence_id=refined_literature.requested_target,
    )
    metrics = _mapping_metrics(refined_literature, mapping_result)
    report_directory.mkdir(parents=True, exist_ok=True)
    _write_json(
        report_directory / "parsed_structure_summary.json",
        _structure_summary_payload(structure_result),
    )
    _write_json(
        report_directory / "mapped_residues.json",
        _mapped_residues_payload(
            structure_result=structure_result,
            refined_literature=refined_literature,
            mapping_result=mapping_result,
            metrics=metrics,
        ),
    )
    stage_passed = _stage3_passed(metrics)
    atomic_write_bytes(
        report_directory / "structure_validation.md",
        _structure_validation_summary(
            structure_result=structure_result,
            refined_literature=refined_literature,
            mapping_result=mapping_result,
            metrics=metrics,
            stage_passed=stage_passed,
        ).encode("utf-8"),
    )
    return Stage3ValidationResult(
        job_id=workspace.job_id,
        stage_passed=stage_passed,
        report_directory=report_directory,
        outputs=_expected_outputs(report_directory),
        metrics=metrics,
    )


def _load_refined_literature(path: Path) -> LiteratureRefinementResult:
    try:
        return LiteratureRefinementResult.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as error:
        raise Stage3ValidationError("invalid_stage2_refined_literature", str(error)) from error


def _mapping_metrics(
    refined_literature: LiteratureRefinementResult,
    mapping_result: SequenceMappingResult,
) -> Stage3MappingMetrics:
    mapped = mapping_result.mapping_result.residue_mappings
    mention_count = len(refined_literature.accepted_mentions)
    unique_literature = {
        _source_residue_key(mention.source_notation)
        for mention in refined_literature.accepted_mentions
    }
    mapped_unique = {
        _source_residue_key(mapping.source_mention.source_notation)
        for mapping in mapped
    }
    ambiguous_count = sum(1 for mapping in mapped if mapping.is_ambiguous)
    mapped_chain_ids = sorted(
        {
            candidate.mapped_residue.chain_id or ""
            for mapping in mapped
            for candidate in mapping.candidates
        }
    )
    return Stage3MappingMetrics(
        literature_mention_count=mention_count,
        unique_literature_residue_count=len(unique_literature),
        mapped_mention_count=len(mapped),
        mapped_unique_residue_count=len(mapped_unique),
        unmatched_mention_count=len(mapping_result.unmatched_mentions),
        ambiguous_mapping_count=ambiguous_count,
        mapping_completeness=(len(mapped) / mention_count if mention_count else 0.0),
        unique_residue_mapping_completeness=(
            len(mapped_unique) / len(unique_literature) if unique_literature else 0.0
        ),
        ambiguity_fraction=(ambiguous_count / len(mapped) if mapped else 0.0),
        chain_count=len(mapping_result.chain_audits),
        mapped_chain_ids=mapped_chain_ids,
    )


def _source_residue_key(source_notation: str) -> str:
    return source_notation.upper().replace(" ", "")


def _stage3_passed(metrics: Stage3MappingMetrics) -> bool:
    return bool(
        metrics.literature_mention_count
        and metrics.mapping_completeness == 1.0
        and metrics.unique_residue_mapping_completeness == 1.0
    )


def _structure_summary_payload(structure_result: StructureParseResult) -> dict[str, Any]:
    return {
        "summary": structure_result.summary.model_dump(mode="json"),
        "model_ids": structure_result.model_ids,
        "residue_record_count": len(structure_result.residue_records),
        "warnings": [warning.model_dump(mode="json") for warning in structure_result.warnings],
        "source_artifact": structure_result.source_artifact.model_dump(mode="json"),
    }


def _mapped_residues_payload(
    *,
    structure_result: StructureParseResult,
    refined_literature: LiteratureRefinementResult,
    mapping_result: SequenceMappingResult,
    metrics: Stage3MappingMetrics,
) -> dict[str, Any]:
    return {
        "target": refined_literature.requested_target,
        "structure_id": structure_result.summary.metadata.structure_id,
        "metrics": metrics.model_dump(mode="json"),
        "mapping_result": mapping_result.mapping_result.model_dump(mode="json"),
        "chain_audits": [item.model_dump(mode="json") for item in mapping_result.chain_audits],
        "residue_attempts": [
            item.model_dump(mode="json") for item in mapping_result.residue_attempts
        ],
        "unmatched_mentions": [
            item.model_dump(mode="json") for item in mapping_result.unmatched_mentions
        ],
        "warnings": [warning.model_dump(mode="json") for warning in mapping_result.warnings],
    }


def _structure_validation_summary(
    *,
    structure_result: StructureParseResult,
    refined_literature: LiteratureRefinementResult,
    mapping_result: SequenceMappingResult,
    metrics: Stage3MappingMetrics,
    stage_passed: bool,
) -> str:
    lines = [
        "# GSK3B Stage 3 Structure Validation",
        "",
        f"- Stage 3 passed: {'yes' if stage_passed else 'no'}",
        f"- Structure ID: {structure_result.summary.metadata.structure_id or 'unknown'}",
        f"- Model IDs: {', '.join(structure_result.model_ids) or 'none'}",
        f"- Chain count: {len(structure_result.summary.chains)}",
        f"- Protein residue records: {len(structure_result.residue_records)}",
        f"- Hetero compounds: {len(structure_result.summary.hetero_compounds)}",
        f"- Literature accepted mention count: {metrics.literature_mention_count}",
        f"- Unique literature residue count: {metrics.unique_literature_residue_count}",
        f"- Mapped mention count: {metrics.mapped_mention_count}",
        f"- Mapped unique residue count: {metrics.mapped_unique_residue_count}",
        f"- Unmatched mention count: {metrics.unmatched_mention_count}",
        f"- Ambiguous mapping count: {metrics.ambiguous_mapping_count}",
        f"- Mapping completeness: {metrics.mapping_completeness:.3f}",
        "- Unique residue mapping completeness: "
        f"{metrics.unique_residue_mapping_completeness:.3f}",
        f"- Ambiguity fraction: {metrics.ambiguity_fraction:.3f}",
        f"- Mapped chain IDs: {', '.join(metrics.mapped_chain_ids) or 'none'}",
        "",
        "## Expected Stage 2 Residue Mapping Checks",
        *[
            (
                f"- {notation}: "
                f"{'mapped' if _notation_mapped(mapping_result, notation) else 'not mapped'}"
            )
            for notation in EXPECTED_STAGE3_RESIDUES
        ],
        "",
        "## Mapped Literature Mentions",
        *(_mapped_mention_lines(mapping_result) or ["- None"]),
        "",
        "## Unmatched Literature Mentions",
        *(
            [
                f"- {item.mention_id}: {item.source_notation}"
                for item in mapping_result.unmatched_mentions
            ]
            or ["- None"]
        ),
        "",
        "## Structure Warnings",
        *(
            [f"- {warning.code}: {warning.message}" for warning in structure_result.warnings]
            or ["- None"]
        ),
        "",
        "No Fpocket, pocket matching, merging, ranking, grid generation, ligand-coordinate "
        "validation, visualization, or Streamlit execution occurred.",
    ]
    return "\n".join(lines) + "\n"


def _notation_mapped(mapping_result: SequenceMappingResult, notation: str) -> bool:
    return any(
        mapping.source_mention.source_notation == notation
        for mapping in mapping_result.mapping_result.residue_mappings
    )


def _mapped_mention_lines(mapping_result: SequenceMappingResult) -> list[str]:
    lines: list[str] = []
    for mapping in mapping_result.mapping_result.residue_mappings:
        chains = sorted(
            {
                candidate.mapped_residue.chain_id or ""
                for candidate in mapping.candidates
            }
        )
        mapped_residues = ", ".join(
            (
                f"{candidate.mapped_residue.chain_id or ''}:"
                f"{candidate.mapped_residue.residue_name}"
                f"{candidate.mapped_residue.residue_number}"
                f"{candidate.mapped_residue.insertion_code or ''}"
            )
            for candidate in mapping.candidates
        )
        ambiguity = "ambiguous" if mapping.is_ambiguous else "resolved"
        lines.append(
            f"- {mapping.source_mention.mention_id}: {mapping.source_mention.source_notation}; "
            f"chains={', '.join(chains)}; {ambiguity}; mapped={mapped_residues}"
        )
    return lines


def _write_json(path: Path, payload: object) -> None:
    atomic_write_bytes(
        path,
        json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"),
    )


def _expected_outputs(report_directory: Path) -> dict[str, Path]:
    return {
        "parsed_structure_summary": report_directory / "parsed_structure_summary.json",
        "mapped_residues": report_directory / "mapped_residues.json",
        "summary": report_directory / "structure_validation.md",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structure", type=Path, default=DEFAULT_STRUCTURE_PATH)
    parser.add_argument("--refined-literature", type=Path, default=DEFAULT_STAGE2_REFINED_REPORT)
    parser.add_argument("--report-directory", type=Path, default=DEFAULT_REPORT_DIR)
    args = parser.parse_args()
    result = run_stage3_gsk3b_structure_validation(
        structure_path=args.structure,
        refined_literature_path=args.refined_literature,
        report_directory=args.report_directory,
    )
    print(f"Stage 3 structure job: {result.job_id}")
    print(f"Summary: {(result.report_directory / 'structure_validation.md').as_posix()}")
    print(f"Stage 3 passed: {'yes' if result.stage_passed else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
