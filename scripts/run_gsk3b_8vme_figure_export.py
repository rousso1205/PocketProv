"""Export GSK3B/8VME publication PyMOL figure assets."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_figures import (
    CaseStudyFigureExportError,
    run_case_study_figure_export,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export GSK3B/8VME publication PyMOL panel assets."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    try:
        result = run_case_study_figure_export(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyFigureExportError as error:
        print(f"Figure export failed: {error}")
        return 1

    print(f"Target: {result.summary.target_id}")
    print(f"Output directory: {result.figures_root}")
    print(f"Panels exported: {result.summary.panel_count}")
    print(f"Selected pocket: {result.summary.selected_pocket_id or 'unavailable'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
