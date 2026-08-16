"""Run only GSK3B/8VME publication evidence consolidation."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_consolidation import (
    CaseStudyEvidenceConsolidationError,
    run_case_study_evidence_consolidation,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    """Run the isolated raw-evidence-to-unique-residue consolidation layer."""

    parser = argparse.ArgumentParser(
        description="Consolidate GSK3B/8VME publication residue evidence."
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
        help="Replace existing evidence consolidation outputs for this case study.",
    )
    args = parser.parse_args()

    try:
        result = run_case_study_evidence_consolidation(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyEvidenceConsolidationError as error:
        print(f"Evidence consolidation failed: {error}")
        return 1

    summary = result.summary
    print(f"Case study: {summary.target_id}")
    print(f"Evidence output: {result.evidence_root.as_posix()}")
    print(f"Total raw evidence records: {summary.total_raw_evidence_records}")
    print(f"Unique normalized residue positions: {summary.unique_normalized_residue_positions}")
    print(f"Unresolved/rejected mentions: {summary.unresolved_or_rejected_mentions}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
