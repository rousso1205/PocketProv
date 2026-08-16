"""Run only GSK3B/8VME geometry-only Fpocket publication export."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_fpocket import (
    CaseStudyFpocketExportError,
    run_case_study_fpocket_export,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    """Run isolated Fpocket candidate export for the publication case study."""

    parser = argparse.ArgumentParser(
        description="Export GSK3B/8VME Fpocket candidates without literature evidence."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="Path to the publication case-study configuration JSON.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace existing Fpocket publication outputs for this case study.",
    )
    args = parser.parse_args()

    try:
        result = run_case_study_fpocket_export(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyFpocketExportError as error:
        print(f"Fpocket publication export failed: {error}")
        return 1

    summary = result.summary
    print(f"Case study: {summary.target_id}")
    print(f"Fpocket output: {result.fpocket_root.as_posix()}")
    print(f"Execution success: {'yes' if summary.fpocket_execution_success else 'no'}")
    print(f"Total pockets detected: {summary.total_pockets_detected}")
    return 0 if summary.fpocket_execution_success else 1


if __name__ == "__main__":
    raise SystemExit(main())
