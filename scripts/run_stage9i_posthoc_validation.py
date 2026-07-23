"""Run Stage 9i retrospective ligand and known-pocket validation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pocket_platform.evaluation.posthoc_validation import (  # noqa: E402
    PosthocValidationError,
    run_posthoc_validation,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--stage9h-results", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    try:
        result = run_posthoc_validation(
            manifest_path=args.manifest,
            stage9h_results=args.stage9h_results,
            output_root=args.output_root,
            overwrite=args.overwrite,
        )
    except PosthocValidationError as error:
        print(f"Stage 9i failed: {error}")
        return 1

    print(f"Output directory: {result.output_directory}")
    print(f"Target count: {result.summary.target_count}")
    print(f"Completed targets: {result.summary.completed_target_count}")
    print(
        "Targets with ligand validation: "
        f"{result.summary.targets_with_ligand_validation_available}"
    )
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
