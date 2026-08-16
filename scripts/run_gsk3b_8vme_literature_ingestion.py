"""Run only GSK3B/8VME publication case-study literature ingestion."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_literature import (
    CaseStudyLiteratureIngestionError,
    run_case_study_literature_ingestion,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    """Run the isolated multi-paper GROBID ingestion layer."""

    parser = argparse.ArgumentParser(
        description="Run only publication case-study PDF ingestion for GSK3B/8VME."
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
        help="Replace existing literature ingestion outputs for this case study.",
    )
    args = parser.parse_args()

    try:
        result = run_case_study_literature_ingestion(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyLiteratureIngestionError as error:
        print(f"Literature ingestion failed: {error}")
        return 1

    summary = result.summary
    print(f"Case study: {summary.target_id}")
    print(f"Requested structure: {summary.requested_structure}")
    print(f"Literature output: {result.literature_root.as_posix()}")
    print(f"PDFs configured: {summary.pdfs_configured}")
    print(f"PDFs found: {summary.pdfs_found}")
    print(f"PDFs successfully parsed: {summary.pdfs_successfully_parsed}")
    print(f"PDFs failed: {summary.pdfs_failed}")
    return 0 if summary.pdfs_failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
