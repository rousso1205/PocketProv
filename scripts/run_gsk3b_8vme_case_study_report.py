"""Generate the factual GSK3B/8VME publication case-study report."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_report import (
    CaseStudyReportError,
    run_case_study_report_generation,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate the GSK3B/8VME publication case-study report."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()

    try:
        result = run_case_study_report_generation(config_path=args.config)
    except CaseStudyReportError as error:
        print(f"Case-study report generation failed: {error}")
        return 1

    print(f"Target: {result.summary.target.get('target_id', 'unavailable')}")
    print(f"Report: {result.report_path}")
    print(f"Summary: {result.summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
