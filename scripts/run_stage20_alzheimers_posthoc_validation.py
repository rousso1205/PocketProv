"""Run Stage 20 Alzheimer's-8 retrospective ligand validation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pocket_platform.evaluation.alzheimers_posthoc_validation import (
    AlzheimerPosthocValidationError,
    run_alzheimers_posthoc_validation,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--benchmark-root",
        type=Path,
        default=Path("data/benchmark/alzheimers-8"),
    )
    parser.add_argument(
        "--stage19-dir",
        type=Path,
        default=Path("data/benchmark/alzheimers-8/results/stage19"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/benchmark/alzheimers-8/results/stage20"),
    )
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)

    try:
        result = run_alzheimers_posthoc_validation(
            benchmark_root=args.benchmark_root,
            stage19_dir=args.stage19_dir,
            output_dir=args.output_dir,
            overwrite=args.overwrite,
        )
    except AlzheimerPosthocValidationError as error:
        print(f"Stage 20 failed: {error}", file=sys.stderr)
        return 1

    print(f"Output directory: {result.output_directory}")
    print(f"Target count: {result.summary.target_count}")
    print(f"Preflight passed: {result.summary.preflight_passed_count}")
    print(f"Evaluated targets: {result.summary.evaluated_target_count}")
    print(
        "Prepared but not evaluable: "
        f"{result.summary.prepared_but_not_evaluable_count}"
    )
    print(f"Failed preflight: {result.summary.failed_preflight_count}")
    print(f"Targets with ligand atoms: {result.summary.targets_with_ligand_atoms}")
    print(
        "Mean ligand box coverage: "
        f"{_format_optional(result.summary.mean_ligand_box_coverage)}"
    )
    print(
        "Mean ligand grid coverage: "
        f"{_format_optional(result.summary.mean_ligand_grid_coverage)}"
    )
    return 0 if result.technical_success else 1


def _format_optional(value: float | None) -> str:
    return "null" if value is None else f"{value:.3f}"


if __name__ == "__main__":
    raise SystemExit(main())
