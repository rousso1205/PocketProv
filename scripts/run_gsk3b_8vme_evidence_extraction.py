"""Run only GSK3B/8VME publication residue-evidence extraction."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_evidence import (
    CaseStudyEvidenceExtractionError,
    run_case_study_evidence_extraction,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    """Run the isolated cleaned-literature-to-evidence export layer."""

    parser = argparse.ArgumentParser(
        description="Extract publication evidence records from cleaned GSK3B/8VME literature."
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
        help="Replace existing evidence extraction outputs for this case study.",
    )
    args = parser.parse_args()

    try:
        result = run_case_study_evidence_extraction(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyEvidenceExtractionError as error:
        print(f"Evidence extraction failed: {error}")
        return 1

    summary = result.summary
    print(f"Case study: {summary.target_id}")
    print(f"Evidence output: {result.evidence_root.as_posix()}")
    print(f"Articles available: {summary.articles_available}")
    print(f"Articles processed: {summary.articles_processed}")
    print(f"Total residue mentions: {summary.total_residue_mentions}")
    print(f"Target-attributed records: {summary.target_attributed_evidence_records}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
