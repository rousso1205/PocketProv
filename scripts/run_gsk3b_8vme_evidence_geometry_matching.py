"""Run isolated evidence-to-geometry matching for the GSK3B/8VME case study."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_matching import (
    CaseStudyEvidenceGeometryError,
    run_case_study_evidence_geometry_matching,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export GSK3B/8VME publication evidence-to-geometry metrics."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    try:
        result = run_case_study_evidence_geometry_matching(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyEvidenceGeometryError as error:
        print(f"Evidence-to-geometry matching failed: {error}")
        return 1

    print(f"Target: {result.summary.target_id}")
    print(f"Output directory: {result.matching_root}")
    print(f"Fpocket candidates: {result.summary.total_fpocket_candidates}")
    print(f"Rankable candidates: {result.summary.rankable_candidates}")
    print(f"Maximum recall pocket: {result.summary.maximum_recall_pocket_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
