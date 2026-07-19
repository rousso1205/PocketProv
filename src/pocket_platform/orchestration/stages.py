"""Stage status records and execution helpers for orchestration."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal, TypeVar

from pydantic import BaseModel, Field

from pocket_platform.exceptions import PocketPlatformError
from pocket_platform.schemas.common import FileArtifact, WarningRecord

StageStatus = Literal["succeeded", "failed", "skipped"]
T = TypeVar("T")


class StageExecutionError(PocketPlatformError):
    """Typed orchestration error containing the failing stage name."""

    def __init__(self, stage_name: str, message: str) -> None:
        self.stage_name = stage_name
        super().__init__(f"{stage_name}: {message}")


class StageRecord(BaseModel):
    """Audit record for one pipeline stage."""

    stage_name: str
    status: StageStatus
    started_at: datetime
    ended_at: datetime
    duration_seconds: float = Field(ge=0.0)
    artifacts_produced: list[FileArtifact] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    skipped_reason: str | None = None


def run_stage(
    *,
    stage_name: str,
    records: list[StageRecord],
    operation: Callable[[], T],
    artifacts: Callable[[T], list[FileArtifact]] | None = None,
    warnings: Callable[[T], list[WarningRecord]] | None = None,
) -> T:
    """Run one required stage and record success or failure metadata."""

    started = datetime.now(UTC)
    try:
        result = operation()
    except PocketPlatformError as error:
        ended = datetime.now(UTC)
        records.append(
            StageRecord(
                stage_name=stage_name,
                status="failed",
                started_at=started,
                ended_at=ended,
                duration_seconds=(ended - started).total_seconds(),
                errors=[str(error)],
            )
        )
        raise StageExecutionError(stage_name, str(error)) from error
    except Exception as error:
        ended = datetime.now(UTC)
        records.append(
            StageRecord(
                stage_name=stage_name,
                status="failed",
                started_at=started,
                ended_at=ended,
                duration_seconds=(ended - started).total_seconds(),
                errors=[str(error)],
            )
        )
        raise StageExecutionError(stage_name, str(error)) from error

    ended = datetime.now(UTC)
    records.append(
        StageRecord(
            stage_name=stage_name,
            status="succeeded",
            started_at=started,
            ended_at=ended,
            duration_seconds=(ended - started).total_seconds(),
            artifacts_produced=artifacts(result) if artifacts else [],
            warnings=warnings(result) if warnings else [],
        )
    )
    return result


def record_skipped_stage(
    *,
    stage_name: str,
    records: list[StageRecord],
    reason: str,
) -> None:
    """Append a deterministic skipped-stage record."""

    timestamp = datetime.now(UTC)
    records.append(
        StageRecord(
            stage_name=stage_name,
            status="skipped",
            started_at=timestamp,
            ended_at=timestamp,
            duration_seconds=0.0,
            skipped_reason=reason,
        )
    )
