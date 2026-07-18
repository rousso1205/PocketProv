"""Protocol for geometric pocket detectors such as Fpocket."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pocket_platform.schemas.fpocket import FpocketRunResult


class PocketDetector(Protocol):
    """Protocol for external geometric pocket detection."""

    def detect_pockets(self, structure_path: Path, output_dir: Path) -> FpocketRunResult:
        """Run pocket detection and return parsed geometric candidates."""
        ...
