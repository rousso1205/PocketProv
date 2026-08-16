"""Run only GSK3B/8VME publication residue-to-structure mapping."""

from __future__ import annotations

import argparse
from pathlib import Path

from pocket_platform.validation.case_study_mapping import (
    CaseStudyResidueMappingError,
    run_case_study_residue_mapping,
)

DEFAULT_CONFIG = Path(
    "data/publication/case_studies/gsk3b-8vme/case_study_config.json"
)


def main() -> int:
    """Run the isolated unique-residue-to-structure mapping layer."""

    parser = argparse.ArgumentParser(
        description="Map consolidated GSK3B/8VME publication residues to structure."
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
        help="Replace existing residue mapping outputs for this case study.",
    )
    args = parser.parse_args()

    try:
        result = run_case_study_residue_mapping(
            config_path=args.config,
            overwrite=args.overwrite,
        )
    except CaseStudyResidueMappingError as error:
        print(f"Residue mapping failed: {error}")
        return 1

    summary = result.summary
    print(f"Case study: {summary.target_id}")
    print(f"Mapping output: {result.mapping_root.as_posix()}")
    print(f"Total unique residues: {summary.total_unique_literature_residues}")
    print(f"Mapped residues: {summary.mapped_residues}")
    print(f"Ambiguous residues: {summary.ambiguous_residues}")
    print(f"Identity mismatches: {summary.identity_mismatches}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
