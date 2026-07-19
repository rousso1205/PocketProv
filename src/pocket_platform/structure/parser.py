"""Gemmi-based PDB/mmCIF parser for auditable structure ingestion."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from pocket_platform.exceptions import InputValidationError, SchemaValidationError
from pocket_platform.jobs.manager import JobManager
from pocket_platform.schemas.common import (
    AtomCoordinate,
    FileArtifact,
    ResidueIdentity,
    WarningRecord,
)
from pocket_platform.schemas.structure import (
    ChainSequence,
    HeteroCompound,
    ProteinStructureSummary,
    StructureMetadata,
    StructureResidue,
)
from pocket_platform.structure.residue_utils import (
    centroid,
    has_incomplete_backbone,
    hetero_role,
    is_modified_amino_acid,
    is_protein_residue,
    is_standard_amino_acid,
    one_letter_code,
    validate_coordinate,
)

SUPPORTED_STRUCTURE_TYPES = {"pdb", "mmcif"}


class ParsedResidueRecord(BaseModel):
    """Detailed residue record preserved for audit before later mapping stages."""

    model_id: str
    identity: ResidueIdentity
    heavy_atom_coordinates: list[AtomCoordinate] = Field(default_factory=list)
    ca_coordinate: AtomCoordinate | None = None
    centroid_coordinate: AtomCoordinate | None = None
    alternate_locations: list[str] = Field(default_factory=list)
    original_numbering: str


class StructureParseResult(BaseModel):
    """Result of structure ingestion without sequence mapping or pocket interpretation."""

    summary: ProteinStructureSummary
    source_artifact: FileArtifact
    model_ids: list[str]
    residue_records: list[ParsedResidueRecord] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)


class StructureParser:
    """Resolve structure artifacts from jobs and parse them with Gemmi."""

    def __init__(self, job_manager: JobManager) -> None:
        self.job_manager = job_manager

    def parse_structure(self, job_id: str, source_artifact: FileArtifact) -> StructureParseResult:
        """Parse a validated PDB/mmCIF artifact from a job manifest."""

        workspace = self.job_manager.require_job(job_id)
        manifest_artifact = _resolve_manifest_artifact(
            self.job_manager.load_artifact_manifest(job_id),
            source_artifact,
        )
        source_path = _resolve_artifact_path(workspace.job_directory, manifest_artifact)
        return parse_structure_file(source_path, manifest_artifact)


def parse_structure_file(source_path: Path, source_artifact: FileArtifact) -> StructureParseResult:
    """Parse a local structure file into locked schemas and parser audit details."""

    if source_artifact.artifact_type not in SUPPORTED_STRUCTURE_TYPES:
        msg = f"unsupported structure artifact type: {source_artifact.artifact_type}"
        raise InputValidationError(msg)
    if source_artifact.artifact_type == "pdb":
        _validate_pdb_coordinate_columns(source_path)

    try:
        gemmi_module = importlib.import_module("gemmi")
        structure = gemmi_module.read_structure(str(source_path))
    except (RuntimeError, ValueError) as error:
        msg = f"failed to parse {source_artifact.artifact_type} structure"
        raise SchemaValidationError(msg) from error

    structure.setup_entities()
    warnings = _unsupported_record_warnings(source_path, source_artifact.artifact_type)
    parsed = _parse_gemmi_structure(structure, source_artifact, warnings)
    if not parsed.summary.residues:
        raise SchemaValidationError("structure contains no protein residues")
    return parsed


def _resolve_manifest_artifact(
    manifest: list[FileArtifact],
    requested_artifact: FileArtifact,
) -> FileArtifact:
    if requested_artifact.artifact_id:
        for artifact in manifest:
            if artifact.artifact_id == requested_artifact.artifact_id:
                return artifact
        raise InputValidationError(
            f"source artifact is not present in the job manifest: {requested_artifact.artifact_id}"
        )
    for artifact in manifest:
        if artifact.path == requested_artifact.path:
            return artifact
    raise InputValidationError("source artifact is not present in the job manifest")


def _resolve_artifact_path(job_directory: Path, artifact: FileArtifact) -> Path:
    if artifact.path.is_absolute():
        raise InputValidationError("structure artifact path must be job-relative")
    candidate = (job_directory / artifact.path).resolve()
    root = job_directory.resolve()
    try:
        candidate.relative_to(root)
    except ValueError as error:
        raise InputValidationError("structure artifact path escapes the job directory") from error
    if not candidate.exists():
        raise InputValidationError(f"structure artifact file is missing: {artifact.path}")
    return candidate


def _parse_gemmi_structure(
    structure: Any,
    source_artifact: FileArtifact,
    warnings: list[WarningRecord],
) -> StructureParseResult:
    model_ids = [_model_id(model, index) for index, model in enumerate(structure, start=1)]
    if len(model_ids) > 1:
        warnings.append(
            WarningRecord(
                code="multiple_models",
                message=f"structure contains multiple models: {', '.join(model_ids)}",
            )
        )

    residue_records: list[ParsedResidueRecord] = []
    summary_residues: list[StructureResidue] = []
    hetero_compounds: list[HeteroCompound] = []
    chain_sequences: dict[str, list[tuple[tuple[int, str | None], str]]] = {}
    seen_summary_residues: set[tuple[str, int, str | None]] = set()
    seen_residue_ids: set[tuple[str, str, int, str | None]] = set()

    for model_index, model in enumerate(structure, start=1):
        model_id = _model_id(model, model_index)
        for chain in model:
            chain_id = str(chain.name or "")
            if chain_id == "":
                warnings.append(
                    WarningRecord(
                        code="blank_chain_id",
                        message=f"model {model_id} contains a blank chain identifier",
                    )
                )
            for residue in chain:
                residue_name = str(residue.name).strip().upper()
                residue_number = int(residue.seqid.num)
                insertion_code = _insertion_code(residue)
                residue_key = (model_id, chain_id, residue_number, insertion_code)
                if residue_key in seen_residue_ids:
                    warnings.append(
                        WarningRecord(
                            code="duplicate_residue_identifier",
                            message=(
                                "duplicate residue identifier observed for "
                                f"model {model_id}, chain {chain_id!r}, residue "
                                f"{residue_number}{insertion_code or ''}"
                            ),
                        )
                    )
                seen_residue_ids.add(residue_key)

                heavy_atoms, ca_coordinate, alternate_locations, atom_names = _parse_atoms(residue)
                if is_protein_residue(residue_name):
                    identity = ResidueIdentity(
                        residue_name=residue_name,
                        residue_number=residue_number,
                        chain_id=chain_id,
                        insertion_code=insertion_code,
                        is_standard_amino_acid=is_standard_amino_acid(residue_name),
                        non_standard_label=(
                            "modified_amino_acid" if is_modified_amino_acid(residue_name) else None
                        ),
                    )
                    centroid_coordinate = centroid(heavy_atoms)
                    residue_records.append(
                        ParsedResidueRecord(
                            model_id=model_id,
                            identity=identity,
                            heavy_atom_coordinates=heavy_atoms,
                            ca_coordinate=ca_coordinate,
                            centroid_coordinate=centroid_coordinate,
                            alternate_locations=alternate_locations,
                            original_numbering=f"{residue_number}{insertion_code or ''}",
                        )
                    )
                    _add_residue_warnings(
                        warnings=warnings,
                        model_id=model_id,
                        identity=identity,
                        residue_name=residue_name,
                        ca_coordinate=ca_coordinate,
                        alternate_locations=alternate_locations,
                        atom_names=atom_names,
                    )

                    summary_key = (chain_id, residue_number, insertion_code)
                    if summary_key not in seen_summary_residues:
                        summary_residues.append(
                            StructureResidue(
                                identity=identity,
                                representative_coordinate=centroid_coordinate,
                                atom_count=len(heavy_atoms),
                                is_missing_coordinates=not heavy_atoms,
                            )
                        )
                        chain_sequences.setdefault(chain_id, []).append(
                            ((residue_number, insertion_code), one_letter_code(residue_name))
                        )
                        seen_summary_residues.add(summary_key)
                else:
                    hetero_compounds.append(
                        HeteroCompound(
                            compound_id=f"{model_id}:{chain_id}:{residue_name}:{residue_number}"
                            f"{insertion_code or ''}",
                            residue_name=residue_name,
                            chain_id=chain_id,
                            residue_number=residue_number,
                            atom_count=len(heavy_atoms),
                            role=hetero_role(residue_name, len(heavy_atoms)),
                        )
                    )

    chains = [
        ChainSequence(chain_id=chain_id, sequence="".join(code for _, code in residues))
        for chain_id, residues in sorted(chain_sequences.items(), key=lambda item: item[0])
    ]
    metadata = StructureMetadata(
        structure_id=str(structure.name or None) if structure.name else None,
        file_format=source_artifact.artifact_type,
        title=_structure_title(structure),
        source_artifact_id=source_artifact.artifact_id or str(source_artifact.path),
    )
    return StructureParseResult(
        summary=ProteinStructureSummary(
            metadata=metadata,
            chains=chains,
            residues=summary_residues,
            hetero_compounds=hetero_compounds,
        ),
        source_artifact=source_artifact,
        model_ids=model_ids,
        residue_records=residue_records,
        warnings=warnings,
    )


def _parse_atoms(
    residue: Any,
) -> tuple[list[AtomCoordinate], AtomCoordinate | None, list[str], set[str]]:
    heavy_atoms: list[AtomCoordinate] = []
    ca_coordinate: AtomCoordinate | None = None
    alternate_locations: set[str] = set()
    atom_names: set[str] = set()
    for atom in residue:
        atom_name = str(atom.name).strip()
        atom_names.add(atom_name)
        altloc = str(atom.altloc).strip()
        if altloc:
            alternate_locations.add(altloc)
        if bool(atom.is_hydrogen()):
            continue
        x = float(atom.pos.x)
        y = float(atom.pos.y)
        z = float(atom.pos.z)
        validate_coordinate(x, y, z)
        coordinate = AtomCoordinate(
            x=x,
            y=y,
            z=z,
            element=str(atom.element.name).strip() or None,
            atom_name=atom_name,
        )
        heavy_atoms.append(coordinate)
        if atom_name == "CA" and ca_coordinate is None:
            ca_coordinate = coordinate
    return heavy_atoms, ca_coordinate, sorted(alternate_locations), atom_names


def _add_residue_warnings(
    *,
    warnings: list[WarningRecord],
    model_id: str,
    identity: ResidueIdentity,
    residue_name: str,
    ca_coordinate: AtomCoordinate | None,
    alternate_locations: list[str],
    atom_names: set[str],
) -> None:
    related_id = _residue_related_id(model_id, identity)
    if alternate_locations:
        warnings.append(
            WarningRecord(
                code="alternate_location",
                message=(
                    f"residue {identity.residue_name}{identity.residue_number}"
                    f"{identity.insertion_code or ''} has alternate locations: "
                    f"{', '.join(alternate_locations)}"
                ),
                related_id=related_id,
            )
        )
    if ca_coordinate is None:
        warnings.append(
            WarningRecord(
                code="missing_c_alpha",
                message=(
                    f"residue {identity.residue_name}{identity.residue_number}"
                    f"{identity.insertion_code or ''} lacks a C-alpha coordinate"
                ),
                related_id=related_id,
            )
        )
    if has_incomplete_backbone(atom_names, residue_name):
        warnings.append(
            WarningRecord(
                code="incomplete_residue",
                message=(
                    f"residue {identity.residue_name}{identity.residue_number}"
                    f"{identity.insertion_code or ''} is missing expected backbone atoms"
                ),
                related_id=related_id,
            )
        )
    if not identity.is_standard_amino_acid:
        warnings.append(
            WarningRecord(
                code="non_standard_residue",
                message=(
                    f"residue {identity.residue_name}{identity.residue_number}"
                    f"{identity.insertion_code or ''} is marked as {identity.non_standard_label}"
                ),
                related_id=related_id,
            )
        )


def _model_id(model: Any, fallback_index: int) -> str:
    number = getattr(model, "num", None)
    if number is not None:
        return str(number)
    name = str(getattr(model, "name", "") or "").strip()
    return name or str(fallback_index)


def _insertion_code(residue: Any) -> str | None:
    code = str(residue.seqid.icode).strip()
    return code or None


def _residue_related_id(model_id: str, identity: ResidueIdentity) -> str:
    return (
        f"{model_id}:{identity.chain_id or ''}:{identity.residue_name}:"
        f"{identity.residue_number}{identity.insertion_code or ''}"
    )


def _structure_title(structure: Any) -> str | None:
    title = None
    if hasattr(structure, "info"):
        info_items = dict(structure.info.items())
        title = info_items.get("_struct.title")
    if title:
        return str(title)
    return None


def _unsupported_record_warnings(source_path: Path, artifact_type: str) -> list[WarningRecord]:
    if artifact_type != "pdb":
        return []
    supported_prefixes = {
        "ATOM",
        "AUTHOR",
        "CONECT",
        "CRYST1",
        "END",
        "ENDMDL",
        "EXPDTA",
        "HEADER",
        "HELIX",
        "HET",
        "HETATM",
        "JRNL",
        "KEYWDS",
        "MASTER",
        "MODEL",
        "MODRES",
        "REMARK",
        "SEQRES",
        "SHEET",
        "SOURCE",
        "SSBOND",
        "TER",
        "TITLE",
    }
    warnings: list[WarningRecord] = []
    for line in source_path.read_text(encoding="utf-8", errors="replace").splitlines():
        record = line[:6].strip()
        if record and record not in supported_prefixes:
            warnings.append(
                WarningRecord(
                    code="unsupported_record",
                    message=f"unsupported PDB record preserved in source input: {record}",
                )
            )
    return warnings


def _validate_pdb_coordinate_columns(source_path: Path) -> None:
    for line_number, line in enumerate(
        source_path.read_text(encoding="utf-8", errors="replace").splitlines(),
        start=1,
    ):
        record = line[:6].strip()
        if record not in {"ATOM", "HETATM"}:
            continue
        if len(line) < 54:
            raise SchemaValidationError(
                f"malformed PDB coordinate record at line {line_number}: line is too short"
            )
        try:
            x = float(line[30:38])
            y = float(line[38:46])
            z = float(line[46:54])
        except ValueError as error:
            raise SchemaValidationError(
                f"malformed PDB coordinate record at line {line_number}"
            ) from error
        validate_coordinate(x, y, z)
