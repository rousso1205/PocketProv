"""Export generated pocket grids through the artifact manager."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
    sha256_bytes,
    unique_destination,
)
from pocket_platform.schemas.common import FileArtifact
from pocket_platform.schemas.grid import GridGenerationResult, GridPoint


def export_grid_xyz(
    *,
    job_directory: Path,
    grid: GridGenerationResult,
    filename: str | None = None,
) -> FileArtifact:
    """Export final grid points as XYZ and register the artifact."""

    content = _xyz_content(grid.points).encode("utf-8")
    return _write_grid_artifact(
        job_directory=job_directory,
        filename=filename or f"{grid.grid_id}.xyz",
        content=content,
        artifact_type="xyz",
        artifact_id=f"grid:{grid.grid_id}:xyz",
        provenance="final grid XYZ export",
    )


def export_grid_pdb(
    *,
    job_directory: Path,
    grid: GridGenerationResult,
    filename: str | None = None,
) -> FileArtifact:
    """Export final grid points as a PDB-like pseudoatom file."""

    content = _pdb_content(grid.points).encode("utf-8")
    return _write_grid_artifact(
        job_directory=job_directory,
        filename=filename or f"{grid.grid_id}.pdb",
        content=content,
        artifact_type="pdb",
        artifact_id=f"grid:{grid.grid_id}:pdb",
        provenance="final grid PDB-like export",
    )


def export_grid_csv(
    *,
    job_directory: Path,
    grid: GridGenerationResult,
    filename: str | None = None,
) -> FileArtifact:
    """Export final grid points as CSV and register the artifact."""

    content = _csv_content(grid.points).encode("utf-8")
    return _write_grid_artifact(
        job_directory=job_directory,
        filename=filename or f"{grid.grid_id}.csv",
        content=content,
        artifact_type="csv",
        artifact_id=f"grid:{grid.grid_id}:csv",
        provenance="final grid CSV export",
    )


def _write_grid_artifact(
    *,
    job_directory: Path,
    filename: str,
    content: bytes,
    artifact_type: str,
    artifact_id: str,
    provenance: str,
) -> FileArtifact:
    destination = unique_destination(job_directory / "grid", filename)
    atomic_write_bytes(destination, content)
    artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=destination,
        artifact_type=artifact_type,
        provenance=provenance,
        artifact_id=artifact_id,
        sha256=sha256_bytes(content),
        generated_by="pocket_platform.grid",
    )
    add_artifact_to_manifest(job_directory, artifact)
    return artifact


def _xyz_content(points: list[GridPoint]) -> str:
    lines = [str(len(points)), "pocket_platform final grid"]
    lines.extend(
        f"X {point.coordinate.x:.3f} {point.coordinate.y:.3f} {point.coordinate.z:.3f}"
        for point in points
    )
    return "\n".join(lines) + "\n"


def _pdb_content(points: list[GridPoint]) -> str:
    lines = []
    for index, point in enumerate(points, start=1):
        lines.append(
            "HETATM"
            f"{index:5d}  GP  GRD A{index:4d}    "
            f"{point.coordinate.x:8.3f}{point.coordinate.y:8.3f}{point.coordinate.z:8.3f}"
            "  1.00  0.00           X"
        )
    lines.append("END")
    return "\n".join(lines) + "\n"


def _csv_content(points: list[GridPoint]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["index", "x", "y", "z", "source_alpha_sphere_id"])
    for index, point in enumerate(points, start=1):
        writer.writerow(
            [
                index,
                f"{point.coordinate.x:.6f}",
                f"{point.coordinate.y:.6f}",
                f"{point.coordinate.z:.6f}",
                point.source_alpha_sphere_id or "",
            ]
        )
    return buffer.getvalue()
