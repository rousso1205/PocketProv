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
    Stage8TargetConfig,
    gsk3b_stage8_target_config,
    load_stage8_target_config,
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
    parser.add_argument(
        "--target-config",
        type=Path,
        help="Optional JSON file containing a Stage8TargetConfig payload.",
    )
    parser.add_argument("--target-id")
    parser.add_argument("--target-name")
    parser.add_argument("--gene-symbol")
    parser.add_argument("--uniprot-id")
    parser.add_argument(
        "--target-alias",
        action="append",
        dest="target_aliases",
        help="Target alias. Repeat the option for multiple aliases.",
    )
    parser.add_argument("--target-sequence")
    parser.add_argument("--target-sequence-id")
    parser.add_argument(
        "--expected-residue",
        action="append",
        dest="expected_residues",
        help="Post-hoc expected residue notation. Repeat for multiple residues.",
    )
    args = parser.parse_args()
    target_config = _target_config_from_args(args)

    result = run_stage8_end_to_end_validation(
        pdf_path=args.pdf,
        structure_path=args.structure,
        report_directory=args.report_directory,
        target_config=target_config,
        settings=AppSettings(),
    )
    print(f"Stage 8 report directory: {result.report_directory.as_posix()}")
    if result.job_id:
        print(f"Stage 8 job: {result.job_id}")
    print(f"Preflight passed: {'yes' if result.preflight.passed else 'no'}")
    print(f"Stage 8 passed: {'yes' if result.stage_passed else 'no'}")
    return result.exit_code


def _target_config_from_args(args: argparse.Namespace) -> Stage8TargetConfig:
    config = load_stage8_target_config(args.target_config) if args.target_config else None
    overrides = {
        "target_id": args.target_id,
        "target_name": args.target_name,
        "gene_symbol": args.gene_symbol,
        "uniprot_id": args.uniprot_id,
        "target_aliases": args.target_aliases,
        "target_sequence": args.target_sequence,
        "target_sequence_id": args.target_sequence_id,
        "expected_residues": tuple(args.expected_residues or ()),
    }
    supplied = {key: value for key, value in overrides.items() if value not in (None, ())}
    if config is not None:
        return Stage8TargetConfig.model_validate(config.model_dump() | supplied)
    if supplied:
        if "target_name" not in supplied:
            raise SystemExit("--target-name is required when overriding target identity")
        return Stage8TargetConfig(**supplied)
    return gsk3b_stage8_target_config()


if __name__ == "__main__":
    raise SystemExit(main())
