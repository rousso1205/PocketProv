"""Reconcile publication case-study provenance from final artifacts."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_provenance import (
    CaseStudyProvenanceError,
    reconcile_publication_case_study_provenance,
)

DEFAULT_CONFIGS = [
    Path("data/publication/case_studies/bace1-7b1e/case_study_config.json"),
    Path("data/publication/case_studies/mapt-8uq7/case_study_config.json"),
]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reconcile publication case-study provenance metadata."
    )
    parser.add_argument(
        "--config",
        type=Path,
        action="append",
        help="Case-study config to reconcile. May be supplied more than once.",
    )
    args = parser.parse_args()
    configs = args.config or DEFAULT_CONFIGS

    try:
        for config in configs:
            result = reconcile_publication_case_study_provenance(config_path=config)
            print(f"target: {result.target_id}")
            print(f"audit: {result.audit_path.as_posix()}")
            print(f"inconsistencies: {len(result.inconsistencies_found)}")
            print(f"reconciled historical failures: {result.reconciled_stage_count}")
            print(f"scientific outputs unchanged: {result.scientific_outputs_unchanged}")
    except CaseStudyProvenanceError as error:
        print(f"Provenance reconciliation failed: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
