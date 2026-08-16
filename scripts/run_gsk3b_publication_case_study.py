"""Run the complete isolated GSK3B/8VME publication case-study workflow."""

from __future__ import annotations

import argparse
import json
import shutil
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from pocket_platform.validation.case_study_config import (
    PublicationCaseStudyConfig,
    gsk3b_8vme_case_study_config,
)
from pocket_platform.validation.case_study_consolidation import (
    run_case_study_evidence_consolidation,
)
from pocket_platform.validation.case_study_evidence import run_case_study_evidence_extraction
from pocket_platform.validation.case_study_figures import run_case_study_figure_export
from pocket_platform.validation.case_study_fpocket import run_case_study_fpocket_export
from pocket_platform.validation.case_study_grid import run_case_study_grid_generation
from pocket_platform.validation.case_study_literature import run_case_study_literature_ingestion
from pocket_platform.validation.case_study_mapping import run_case_study_residue_mapping
from pocket_platform.validation.case_study_matching import (
    run_case_study_evidence_geometry_matching,
)
from pocket_platform.validation.case_study_ranking import run_case_study_explainable_ranking
from pocket_platform.validation.case_study_report import run_case_study_report_generation
from pocket_platform.validation.case_study_retrospective import (
    run_case_study_retrospective_validation,
)
from pocket_platform.validation.case_study_runtime import RuntimeRecorder, write_runtime_summary

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the full isolated GSK3B/8VME publication case study."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--literature-directory", type=Path)
    parser.add_argument("--structure", type=Path)
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--continue-on-stage-failure", action="store_true")
    args = parser.parse_args()

    try:
        config_path = _resolve_config(
            config_path=args.config,
            output_root=args.output_root,
            structure=args.structure,
            literature_directory=args.literature_directory,
        )
        exit_code = run_publication_case_study(
            config_path=config_path,
            overwrite=args.overwrite,
            continue_on_stage_failure=args.continue_on_stage_failure,
        )
    except (OSError, ValueError, ValidationError) as error:
        print(f"Publication case study failed before execution: {error}")
        return 1
    return exit_code


def run_publication_case_study(
    *,
    config_path: Path,
    overwrite: bool = False,
    continue_on_stage_failure: bool = False,
) -> int:
    """Run all publication case-study stages in deterministic order."""

    config = _load_config(config_path)
    case_root = config_path.parent
    recorder = RuntimeRecorder(
        target_id=config.case_study_id,
        case_root=case_root,
        input_pdf_count=len(config.configured_literature_files()),
    )
    stages: list[tuple[str, Callable[[], object]]] = [
        (
            "literature_ingestion",
            lambda: run_case_study_literature_ingestion(
                config_path=config_path,
                overwrite=overwrite,
            ),
        ),
        (
            "evidence_extraction",
            lambda: run_case_study_evidence_extraction(
                config_path=config_path,
                overwrite=overwrite,
            ),
        ),
        (
            "evidence_consolidation",
            lambda: run_case_study_evidence_consolidation(
                config_path=config_path,
                overwrite=overwrite,
            ),
        ),
        (
            "residue_mapping",
            lambda: run_case_study_residue_mapping(config_path=config_path, overwrite=overwrite),
        ),
        (
            "fpocket_export",
            lambda: run_case_study_fpocket_export(config_path=config_path, overwrite=overwrite),
        ),
        (
            "evidence_geometry_matching",
            lambda: run_case_study_evidence_geometry_matching(
                config_path=config_path,
                overwrite=overwrite,
            ),
        ),
        (
            "explainable_ranking",
            lambda: run_case_study_explainable_ranking(
                config_path=config_path,
                overwrite=overwrite,
            ),
        ),
        (
            "grid_generation",
            lambda: run_case_study_grid_generation(config_path=config_path, overwrite=overwrite),
        ),
        (
            "retrospective_validation",
            lambda: run_case_study_retrospective_validation(
                config_path=config_path,
                overwrite=overwrite,
            ),
        ),
        (
            "figure_export",
            lambda: run_case_study_figure_export(config_path=config_path, overwrite=overwrite),
        ),
        (
            "case_study_report",
            lambda: run_case_study_report_generation(config_path=config_path),
        ),
    ]
    failed = False
    for stage_name, stage in stages:
        try:
            recorder.run(stage_name, stage)
        except Exception as error:
            failed = True
            print(f"{stage_name}: failed: {error}")
            if not continue_on_stage_failure:
                break
        else:
            print(f"{stage_name}: succeeded")
    runtime_path = write_runtime_summary(case_root, recorder.summary())
    if not failed:
        run_case_study_report_generation(config_path=config_path)
    _print_completion_summary(config_path, runtime_path)
    return 1 if failed else 0


def _resolve_config(
    *,
    config_path: Path,
    output_root: Path | None,
    structure: Path | None,
    literature_directory: Path | None,
) -> Path:
    if output_root is None and structure is None and literature_directory is None:
        return config_path
    config = _load_config(config_path) if config_path.exists() else gsk3b_8vme_case_study_config()
    root = output_root or Path(config.case_study_root)
    root.mkdir(parents=True, exist_ok=True)
    input_root = root / "input"
    input_root.mkdir(parents=True, exist_ok=True)
    structure_path = config.structure_path
    if structure is not None:
        destination = input_root / structure.name
        if structure.resolve() != destination.resolve():
            shutil.copy2(structure, destination)
        structure_path = f"input/{destination.name}"
    literature_files = config.configured_literature_files()
    if literature_directory is not None:
        pdfs = sorted(literature_directory.glob("*.pdf"))
        for pdf in pdfs:
            destination = input_root / pdf.name
            if pdf.resolve() != destination.resolve():
                shutil.copy2(pdf, destination)
        literature_files = [f"input/{pdf.name}" for pdf in pdfs]
    updated = config.model_copy(
        update={
            "case_study_root": root.as_posix(),
            "structure_path": structure_path,
            "literature_pdf_paths": literature_files,
            "literature_files": literature_files,
        },
        deep=True,
    )
    resolved_path = root / "case_study_config.json"
    resolved_path.write_text(updated.to_json_text(), encoding="utf-8")
    return resolved_path


def _print_completion_summary(config_path: Path, runtime_path: Path) -> None:
    case_root = config_path.parent
    summary = _load_json(case_root / "case_study_summary.json")
    ranking = _load_json(case_root / "ranking" / "ranking_summary.json")
    matching = _load_json(case_root / "matching" / "evidence_geometry_summary.json")
    mapping = _load_json(case_root / "mapping" / "mapping_summary.json")
    fpocket = _load_json(case_root / "fpocket" / "fpocket_summary.json")
    grid = _load_json(case_root / "grid" / "grid_summary.json")
    validation = _load_json(case_root / "validation" / "validation_summary.json")
    config = _load_config(config_path)
    print(f"target: {config.target_config.target_name}")
    print(f"PDB: {config.requested_pdb}")
    print(f"PDFs processed: {_value(summary.get('literature'), 'pdfs_successfully_parsed')}")
    print(f"unique residues: {_value(mapping, 'total_unique_literature_residues')}")
    print(f"mapped residues: {_value(mapping, 'mapped_residues')}")
    print(f"Fpocket candidates: {_value(fpocket, 'total_pockets_detected')}")
    print(f"rankable candidates: {_value(matching, 'rankable_candidates')}")
    print(f"selected pocket: {_value(ranking, 'selected_pocket_id')}")
    print(f"recall: {_value(matching, 'maximum_recall')}")
    print(f"precision: {_value(matching, 'maximum_precision')}")
    print(f"Jaccard: {_value(matching, 'maximum_jaccard')}")
    print(f"grid points: {_value(grid, 'final_grid_point_count')}")
    print(f"validation metrics: {_value(validation, 'ligand_box_coverage')}")
    print(f"runtime summary: {runtime_path.as_posix()}")
    print(f"output directory: {case_root.as_posix()}")


def _value(payload: object, key: str) -> object:
    if not isinstance(payload, dict):
        return "unavailable"
    value = payload.get(key)
    return "unavailable" if value is None else value


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    return PublicationCaseStudyConfig.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _load_json(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


if __name__ == "__main__":
    raise SystemExit(main())
