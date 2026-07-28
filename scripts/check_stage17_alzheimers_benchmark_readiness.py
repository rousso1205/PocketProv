"""Check Stage 17 Alzheimer's eight-target benchmark readiness."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pocket_platform.evaluation.alzheimers_benchmark_readiness import (  # noqa: E402
    AlzheimerBenchmarkReadinessError,
    evaluate_alzheimers_benchmark_readiness,
    write_alzheimers_readiness_outputs,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--benchmark-root",
        type=Path,
        default=Path("data/benchmark/alzheimers-8"),
        help="Stage 17 benchmark root directory.",
    )
    parser.add_argument(
        "--generated-at",
        default=None,
        help="Optional deterministic timestamp for readiness report generation.",
    )
    args = parser.parse_args()

    try:
        report = evaluate_alzheimers_benchmark_readiness(
            benchmark_root=args.benchmark_root,
            generated_at=args.generated_at,
        )
        write_alzheimers_readiness_outputs(report, args.benchmark_root)
    except AlzheimerBenchmarkReadinessError as error:
        print(f"Stage 17 readiness failed: {error}")
        return 1

    print(f"Benchmark name: {report.benchmark_name}")
    print(f"Milestone: {report.milestone}")
    print(f"Targets: {report.target_count}")
    print(f"Ready for Stage 8: {report.readiness_summary.ready_for_stage8_count}")
    print(f"Ready for Stage 9: {report.readiness_summary.ready_for_stage9_count}")
    print(f"Ready for publication: {report.readiness_summary.ready_for_publication_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
