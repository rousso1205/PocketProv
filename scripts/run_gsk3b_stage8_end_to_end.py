"""Run Stage 8 GSK3B end-to-end orchestration validation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pocket_platform.config import AppSettings  # noqa: E402
from pocket_platform.validation.stage8 import (  # noqa: E402
    run_stage8_end_to_end_validation,
)

DEFAULT_PDF_PATH = Path("data/validation/gsk3b/input/gsk3b_morin_paper.pdf")
DEFAULT_STRUCTURE_PATH = Path("data/validation/gsk3b/input/6AE3.pdb")
DEFAULT_REPORT_DIR = Path("data/validation/gsk3b/reports/stage8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF_PATH)
    parser.add_argument("--structure", type=Path, default=DEFAULT_STRUCTURE_PATH)
    parser.add_argument("--report-directory", type=Path, default=DEFAULT_REPORT_DIR)
    args = parser.parse_args()

    result = run_stage8_end_to_end_validation(
        pdf_path=args.pdf,
        structure_path=args.structure,
        report_directory=args.report_directory,
        settings=AppSettings(),
    )
    print(f"Stage 8 report directory: {result.report_directory.as_posix()}")
    if result.job_id:
        print(f"Stage 8 job: {result.job_id}")
    print(f"Preflight passed: {'yes' if result.preflight.passed else 'no'}")
    print(f"Stage 8 passed: {'yes' if result.stage_passed else 'no'}")
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
