"""Parser for real Fpocket output directories."""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field

from pocket_platform.exceptions import FpocketMissingOutputError, MalformedFpocketOutputError
from pocket_platform.fpocket.residue_parser import (
    ParsedAtomRecord,
    deduplicate_residues,
    parse_atom_records,
)
from pocket_platform.jobs.artifacts import (
    add_artifact_to_manifest,
    create_file_artifact,
    sha256_bytes,
)
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, WarningRecord
from pocket_platform.schemas.fpocket import (
    AlphaSphere,
    FpocketCandidate,
    FpocketDescriptorSet,
)

POCKET_HEADER_PATTERN = re.compile(r"^Pocket\s+(\d+)\s*:?\s*$", re.IGNORECASE)
POCKET_FILE_PATTERN = re.compile(r"pocket(\d+)_(atm|vert)\.(pdb|pqr)$", re.IGNORECASE)
MALFORMED_POCKET_FILE_PATTERN = re.compile(
    r"pocket.+_(atm|vert)\.(pdb|pqr)$",
    re.IGNORECASE,
)


class ParsedPocketAtom(BaseModel):
    """Pocket atom parsed from `pocket*_atm.pdb` for audit and future geometry use."""

    atom_id: str
    candidate_id: str
    atom_name: str
    residue_name: str
    chain_id: str | None = None
    residue_number: int
    insertion_code: str | None = None
    coordinate: AtomCoordinate


class FpocketParseResult(BaseModel):
    """Parsed Fpocket candidates and atom-level audit records."""

    candidates: list[FpocketCandidate] = Field(default_factory=list)
    pocket_atoms: dict[str, list[ParsedPocketAtom]] = Field(default_factory=dict)
    source_files: list[FileArtifact] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)


def parse_fpocket_output(
    *,
    output_directory: Path,
    job_directory: Path,
    output_directory_artifact: FileArtifact,
) -> FpocketParseResult:
    """Parse Fpocket raw output files from one job-relative output directory."""

    if not output_directory.exists() or not output_directory.is_dir():
        raise FpocketMissingOutputError("Fpocket output directory is missing")

    info_path = _single_info_file(output_directory)
    info_artifact = _artifact_for_existing_file(
        job_directory=job_directory,
        path=info_path,
        artifact_type="fpocket_info",
        artifact_id="fpocket:info",
        provenance="fpocket descriptor output",
    )
    descriptor_blocks = parse_info_file(info_path.read_text(encoding="utf-8"))
    pocket_files = _pocket_files(output_directory)
    if not pocket_files:
        searched = _searched_pocket_directories(output_directory, job_directory)
        raise FpocketMissingOutputError(
            "Fpocket output contains no pocket atom or vertex files; "
            f"searched: {', '.join(searched)}"
        )

    candidates: list[FpocketCandidate] = []
    pocket_atoms: dict[str, list[ParsedPocketAtom]] = {}
    source_files = [info_artifact, output_directory_artifact]
    warnings: list[WarningRecord] = []
    pocket_ids = sorted(set(descriptor_blocks) | set(pocket_files))
    for pocket_number in pocket_ids:
        candidate_id = f"pocket{pocket_number}"
        atom_path = pocket_files.get(pocket_number, {}).get("atm")
        vertex_path = pocket_files.get(pocket_number, {}).get("vert")
        if atom_path is None:
            raise FpocketMissingOutputError(f"missing atom file for {candidate_id}")
        if vertex_path is None:
            raise FpocketMissingOutputError(f"missing vertex file for {candidate_id}")

        atom_artifact = _artifact_for_existing_file(
            job_directory=job_directory,
            path=atom_path,
            artifact_type="fpocket_pocket_atoms",
            artifact_id=f"fpocket:{candidate_id}:atoms",
            provenance="fpocket pocket atom output",
        )
        vertex_artifact = _artifact_for_existing_file(
            job_directory=job_directory,
            path=vertex_path,
            artifact_type="fpocket_alpha_spheres",
            artifact_id=f"fpocket:{candidate_id}:vertices",
            provenance="fpocket alpha-sphere vertex output",
        )
        atom_records = parse_atom_records(
            atom_path.read_text(encoding="utf-8"),
            source=atom_path.name,
        )
        if not atom_records:
            raise MalformedFpocketOutputError(f"{atom_path.name} contains no pocket atoms")
        vertex_records = parse_atom_records(
            vertex_path.read_text(encoding="utf-8"),
            source=vertex_path.name,
        )
        alpha_spheres = _alpha_spheres_from_records(candidate_id, vertex_records, warnings)
        descriptors = _descriptor_set(
            descriptor_blocks.get(pocket_number, {}),
            info_artifact.artifact_id,
            len(alpha_spheres),
        )
        pocket_atoms[candidate_id] = [
            ParsedPocketAtom(
                atom_id=f"{candidate_id}:atom:{record.serial}",
                candidate_id=candidate_id,
                atom_name=record.atom_name,
                residue_name=record.residue.residue_name,
                chain_id=record.residue.chain_id,
                residue_number=record.residue.residue_number,
                insertion_code=record.residue.insertion_code,
                coordinate=record.coordinate,
            )
            for record in atom_records
        ]
        candidate_source_files = [info_artifact, atom_artifact, vertex_artifact]
        candidates.append(
            FpocketCandidate(
                candidate_id=candidate_id,
                descriptors=descriptors,
                residues=deduplicate_residues(atom_records),
                alpha_spheres=alpha_spheres,
                pocket_atom_file=atom_artifact,
                source_files=candidate_source_files,
            )
        )
        source_files.extend([atom_artifact, vertex_artifact])

    return FpocketParseResult(
        candidates=candidates,
        pocket_atoms=pocket_atoms,
        source_files=_deduplicate_artifacts(source_files),
        warnings=warnings,
    )


def parse_info_file(text: str) -> dict[int, dict[str, float]]:
    """Parse Fpocket descriptor blocks from an info file."""

    blocks: dict[int, dict[str, float]] = {}
    current_pocket: int | None = None
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        header = POCKET_HEADER_PATTERN.match(stripped)
        if header:
            current_pocket = int(header.group(1))
            blocks.setdefault(current_pocket, {})
            continue
        if current_pocket is None or ":" not in stripped:
            continue
        key, raw_value = stripped.split(":", 1)
        normalized_key = _descriptor_key(key)
        if normalized_key is None:
            continue
        try:
            blocks[current_pocket][normalized_key] = float(raw_value.strip().split()[0])
        except (IndexError, ValueError) as error:
            raise MalformedFpocketOutputError(
                f"malformed descriptor value in info file at line {line_number}"
            ) from error
    if not blocks:
        raise MalformedFpocketOutputError("Fpocket info file contains no pocket descriptor blocks")
    return blocks


def _descriptor_key(raw_key: str) -> str | None:
    key = raw_key.casefold().replace("-", " ").replace("_", " ")
    if "druggability" in key and "score" in key:
        return "druggability_score"
    if "score" in key:
        return "score"
    if "volume" in key:
        return "volume"
    if "alpha" in key and "sphere" in key and ("number" in key or "count" in key):
        return "alpha_sphere_count"
    if "mean" in key and "alpha" in key and "radius" in key:
        return "mean_alpha_sphere_radius"
    return None


def _descriptor_set(
    descriptors: dict[str, float],
    source_artifact_id: str | None,
    parsed_alpha_sphere_count: int,
) -> FpocketDescriptorSet:
    has_vertex_alpha_count = parsed_alpha_sphere_count > 0
    missing_reasons = {
        name: "descriptor not present in Fpocket info file"
        for name in [
            "score",
            "druggability_score",
            "volume",
            "alpha_sphere_count",
            "mean_alpha_sphere_radius",
        ]
        if name not in descriptors
        and not (name == "alpha_sphere_count" and has_vertex_alpha_count)
    }
    alpha_sphere_count = descriptors.get("alpha_sphere_count")
    return FpocketDescriptorSet(
        score=descriptors.get("score"),
        druggability_score=descriptors.get("druggability_score"),
        volume=descriptors.get("volume"),
        alpha_sphere_count=(
            int(alpha_sphere_count)
            if alpha_sphere_count is not None
            else parsed_alpha_sphere_count
            if parsed_alpha_sphere_count
            else None
        ),
        mean_alpha_sphere_radius=descriptors.get("mean_alpha_sphere_radius"),
        descriptor_source_artifact_id=source_artifact_id,
        missing_descriptor_reasons=missing_reasons,
    )


def _alpha_spheres_from_records(
    candidate_id: str,
    records: list[ParsedAtomRecord],
    warnings: list[WarningRecord],
) -> list[AlphaSphere]:
    alpha_spheres: list[AlphaSphere] = []
    for record in records:
        if record.radius_angstrom is None:
            warnings.append(
                WarningRecord(
                    code="missing_alpha_sphere_radius",
                    message=f"alpha sphere {record.serial} lacks a parseable radius",
                    related_id=candidate_id,
                )
            )
            continue
        alpha_spheres.append(
            AlphaSphere(
                sphere_id=f"{candidate_id}:sphere:{record.serial}",
                center=record.coordinate,
                radius_angstrom=record.radius_angstrom,
            )
        )
    return alpha_spheres


def _single_info_file(output_directory: Path) -> Path:
    matches = sorted(output_directory.glob("*_info.txt"))
    if not matches:
        raise FpocketMissingOutputError("Fpocket info file is missing")
    if len(matches) > 1:
        raise MalformedFpocketOutputError("Fpocket output contains multiple info files")
    return matches[0]


def _pocket_files(output_directory: Path) -> dict[int, dict[str, Path]]:
    files: dict[int, dict[str, Path]] = {}
    seen: dict[tuple[int, str], Path] = {}
    for directory in _pocket_file_directories(output_directory):
        for path in sorted(directory.iterdir(), key=lambda item: item.name.casefold()):
            if not path.is_file():
                continue
            match = POCKET_FILE_PATTERN.fullmatch(path.name)
            if match is None:
                if MALFORMED_POCKET_FILE_PATTERN.fullmatch(path.name):
                    raise MalformedFpocketOutputError(
                        f"malformed Fpocket pocket filename: {path.name}"
                    )
                continue
            pocket_number = int(match.group(1))
            kind = match.group(2).lower()
            key = (pocket_number, kind)
            if key in seen:
                raise MalformedFpocketOutputError(
                    f"duplicate Fpocket {kind} file for pocket{pocket_number}"
                )
            seen[key] = path
            files.setdefault(pocket_number, {})[kind] = path
    return files


def _pocket_file_directories(output_directory: Path) -> list[Path]:
    """Return supported Fpocket pocket-file layouts in deterministic precedence order."""

    candidates = [output_directory / "pockets", output_directory]
    return [path for path in candidates if path.exists() and path.is_dir()]


def _searched_pocket_directories(output_directory: Path, job_directory: Path) -> list[str]:
    directories = [output_directory / "pockets", output_directory]
    return [_relative_label(path, job_directory) for path in directories]


def _relative_label(path: Path, job_directory: Path) -> str:
    try:
        return str(path.relative_to(job_directory))
    except ValueError:
        return path.name


def _artifact_for_existing_file(
    *,
    job_directory: Path,
    path: Path,
    artifact_type: str,
    artifact_id: str,
    provenance: str,
) -> FileArtifact:
    artifact = create_file_artifact(
        job_directory=job_directory,
        saved_path=path,
        artifact_type=artifact_type,
        provenance=provenance,
        artifact_id=artifact_id,
        sha256=sha256_bytes(path.read_bytes()) if path.is_file() else None,
        generated_by="pocket_platform.fpocket",
    )
    add_artifact_to_manifest(job_directory, artifact)
    return artifact


def _deduplicate_artifacts(artifacts: list[FileArtifact]) -> list[FileArtifact]:
    deduped: dict[str | None, FileArtifact] = {}
    for artifact in artifacts:
        deduped[artifact.artifact_id or str(artifact.path)] = artifact
    return list(deduped.values())
