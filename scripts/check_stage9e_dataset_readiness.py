"""Check Stage 9e real benchmark dataset readiness."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pocket_platform.evaluation.dataset_readiness import (  # noqa: E402
    DatasetReadinessError,
    evaluate_dataset_readiness,
    write_readiness_outputs,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output-directory", type=Path)
    args = parser.parse_args()

    try:
        report = evaluate_dataset_readiness(manifest_path=args.manifest)
        if args.output_directory is not None:
            write_readiness_outputs(report, args.output_directory)
    except DatasetReadinessError as error:
        print(f"Stage 9e readiness failed: {error}")
        return 1

    print(f"Benchmark ID: {report.benchmark_id}")
    print(f"Overall status: {report.overall_status.value}")
    print(f"Targets: {report.target_count}")
    print(f"Ready targets: {report.ready_target_count}")
    print(f"GSK3B frozen artifacts: {report.gsk3b_frozen_artifact_status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
