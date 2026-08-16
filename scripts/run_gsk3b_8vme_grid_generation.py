"""Run isolated publication grid generation for the GSK3B/8VME case study."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_grid import (
    CaseStudyGridError,
    run_case_study_grid_generation,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export GSK3B/8VME publication docking grid."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    try:
        result = run_case_study_grid_generation(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyGridError as error:
        print(f"Grid generation failed: {error}")
        return 1

    print(f"Target: {result.summary.target_id}")
    print(f"Output directory: {result.grid_root}")
    print(f"Selected pocket: {result.summary.selected_pocket_id}")
    print(f"Final grid points: {result.summary.final_grid_point_count}")
    print(f"Docking box available: {'yes' if result.docking_box else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
