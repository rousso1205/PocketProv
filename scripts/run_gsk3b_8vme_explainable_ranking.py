"""Run isolated explainable ranking for the GSK3B/8VME case study."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_ranking import (
    CaseStudyRankingError,
    run_case_study_explainable_ranking,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export GSK3B/8VME publication explainable pocket ranking."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    try:
        result = run_case_study_explainable_ranking(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyRankingError as error:
        print(f"Explainable ranking failed: {error}")
        return 1

    print(f"Target: {result.summary.target_id}")
    print(f"Output directory: {result.ranking_root}")
    print(f"Candidates: {result.summary.total_candidates}")
    print(f"Rankable candidates: {result.summary.rankable_candidates}")
    print(f"Selected pocket: {result.summary.selected_pocket_id or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
