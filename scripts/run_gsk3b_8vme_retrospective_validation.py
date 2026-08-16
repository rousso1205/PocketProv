"""Run isolated retrospective validation for the GSK3B/8VME case study."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_retrospective import (
    CaseStudyRetrospectiveValidationError,
    run_case_study_retrospective_validation,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run GSK3B/8VME post-hoc retrospective structural validation."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    try:
        result = run_case_study_retrospective_validation(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyRetrospectiveValidationError as error:
        print(f"Retrospective validation failed: {error}")
        return 1

    print(f"Target: {result.summary.target_id}")
    print(f"Output directory: {result.validation_root}")
    print(f"Selected pocket: {result.summary.selected_pocket or 'unavailable'}")
    print(f"Ligand atoms: {result.summary.ligand_atom_count}")
    print(f"Leakage audit passed: {'yes' if result.summary.leakage_audit_passed else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
