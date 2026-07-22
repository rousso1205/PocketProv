"""Run a Stage 9c benchmark-only policy comparison."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pocket_platform.evaluation.benchmark_runner import (  # noqa: E402
    BenchmarkRunnerError,
    run_policy_benchmark,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--benchmark-id")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--target-id")
    parser.add_argument("--target-class")
    parser.add_argument("--benchmark-split")
    parser.add_argument("--strict-adapter-mode", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        result = run_policy_benchmark(
            manifest_path=args.manifest,
            output_root=args.output_root,
            benchmark_id=args.benchmark_id,
            overwrite=args.overwrite,
            target_id=args.target_id,
            target_class=args.target_class,
            benchmark_split=args.benchmark_split,
            strict_adapter_mode=args.strict_adapter_mode,
            dry_run=args.dry_run,
        )
    except BenchmarkRunnerError as error:
        print(f"Stage 9c failed: {error}")
        return 1

    print(f"Benchmark ID: {result.benchmark_id}")
    print(f"Dry run: {'yes' if result.dry_run else 'no'}")
    print(f"Target count: {len(result.target_summaries) or len(result.planned_targets)}")
    print(f"Candidate count: {len(result.candidate_records)}")
    if result.benchmark_summary is not None:
        print(f"Baseline eligible: {result.benchmark_summary.baseline_eligible_count}")
        print(f"Recall eligible: {result.benchmark_summary.recall_eligible_count}")
        print(f"MMEF eligible: {result.benchmark_summary.mmef_eligible_count}")
    print(f"Output directory: {result.output_directory}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
