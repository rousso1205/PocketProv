"""Run a Stage 9d pilot multi-protein benchmark."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pocket_platform.evaluation.pilot_runner import (  # noqa: E402
    PilotBenchmarkError,
    run_pilot_benchmark,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--benchmark-id")
    parser.add_argument("--target-id")
    parser.add_argument("--target-class")
    parser.add_argument("--frozen-output-only", action="store_true", default=True)
    parser.add_argument("--execute-stage8", action="store_true")
    parser.add_argument("--run-retrospective-validation", action="store_true")
    parser.add_argument("--strict-target-mode", action="store_true")
    parser.add_argument("--continue-on-target-failure", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        result = run_pilot_benchmark(
            manifest_path=args.manifest,
            output_root=args.output_root,
            benchmark_id=args.benchmark_id,
            target_id=args.target_id,
            target_class=args.target_class,
            frozen_output_only=args.frozen_output_only,
            execute_stage8=args.execute_stage8,
            run_retrospective_validation=args.run_retrospective_validation,
            strict_target_mode=args.strict_target_mode,
            continue_on_target_failure=args.continue_on_target_failure or None,
            overwrite=args.overwrite,
            dry_run=args.dry_run,
        )
    except PilotBenchmarkError as error:
        print(f"Stage 9d failed: {error}")
        return 1

    print(f"Benchmark ID: {result.benchmark_id}")
    print(f"Dry run: {'yes' if result.dry_run else 'no'}")
    print(f"Target count: {len(result.target_results) or len(result.planned_targets)}")
    if result.summary is not None:
        print(f"Completed targets: {result.summary.completed_target_count}")
        print(f"Candidate count: {result.summary.candidate_count}")
        print(f"MMEF eligible: {result.summary.mmef_eligible_count}")
    print(f"Output directory: {result.output_directory}")
    return 0 if result.technical_success or result.dry_run else 1


if __name__ == "__main__":
    raise SystemExit(main())
