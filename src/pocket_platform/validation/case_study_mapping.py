"""Map consolidated publication evidence residues onto a case-study structure.

This isolated layer consumes unique literature-supported residues and maps them
through the production structure parser and sequence mapper. It does not run
GROBID, LLM extraction, Fpocket, ranking, grid generation, or retrospective
ligand validation.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import PocketPlatformError
from pocket_platform.jobs.artifacts import sha256_bytes
from pocket_platform.mapping.sequence_mapper import SequenceMapper, SequenceMappingResult
from pocket_platform.schemas.common import EvidenceSpan, FileArtifact, ResidueIdentity
from pocket_platform.schemas.literature import ExtractedResidueMention
from pocket_platform.structure.parser import StructureParseResult, parse_structure_file
from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig
from pocket_platform.validation.case_study_consolidation import UniqueResidueEvidence

MappingStatus = Literal[
    "mapped",
    "unmapped",
    "ambiguous",
    "identity_mismatch",
    "structure_missing",
    "mapping_error",
]

CSV_COLUMNS = [
    "unique_residue_id",
    "literature_residue_name",
    "literature_residue_number",
    "normalized_literature_label",
    "supporting_article_count",
    "support_category",
    "mapping_status",
    "mapped_chain",
    "mapped_pdb_residue_name",
    "mapped_pdb_residue_number",
    "insertion_code",
    "mapped_normalized_label",
    "residue_identity_agreement",
    "mapping_method",
    "sequence_alignment_position",
    "mapping_confidence",
    "ambiguity_flag",
    "candidate_mappings",
    "mapping_warnings",
]
UNMAPPED_COLUMNS = [
    "unique_residue_id",
    "normalized_literature_label",
    "supporting_article_count",
    "support_category",
    "mapping_status",
    "reason",
    "mapping_warnings",
]


class CaseStudyResidueMappingError(RuntimeError):
    """Raised when isolated case-study residue mapping cannot run technically."""


class CandidateMappingExport(BaseModel):
    """Publication-facing candidate structure mapping."""

    chain_id: str | None
    residue_name: str
    residue_number: int
    insertion_code: str | None = None
    normalized_label: str
    method: str
    confidence: float = Field(ge=0.0, le=1.0)
    sequence_alignment_position: int | None = None


class PublicationResidueMapping(BaseModel):
    """One unique literature residue mapped or retained as unmapped."""

    unique_residue_id: str
    literature_residue_name: str
    literature_residue_number: int
    normalized_literature_label: str
    supporting_article_count: int = Field(ge=0)
    support_category: str
    source_unique_residue: UniqueResidueEvidence
    mapping_status: MappingStatus
    mapped_chain: str | None = None
    mapped_pdb_residue_name: str | None = None
    mapped_pdb_residue_number: int | None = None
    insertion_code: str | None = None
    mapped_normalized_label: str | None = None
    residue_identity_agreement: bool | None = None
    mapping_method: str | None = None
    sequence_alignment_position: int | None = None
    mapping_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    ambiguity_flag: bool = False
    candidate_mappings: list[CandidateMappingExport] = Field(default_factory=list)
    mapping_warnings: list[str] = Field(default_factory=list)


class StructureSummaryExport(BaseModel):
    """Descriptive structure characterization for publication mapping."""

    requested_pdb: str
    structure_file_parsed_successfully: bool
    available_protein_chains: list[str] = Field(default_factory=list)
    sequence_length_by_chain: dict[str, int] = Field(default_factory=dict)
    hetero_residues_detected: list[dict[str, str | int | None]] = Field(default_factory=list)
    missing_residue_gaps: list[dict[str, int | str | None]] = Field(default_factory=list)
    insertion_codes_present: list[dict[str, int | str | None]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ResidueMappingSummary(BaseModel):
    """Aggregate publication mapping statistics."""

    target_id: str
    generated_at: str
    total_unique_literature_residues: int = Field(ge=0)
    mapped_residues: int = Field(ge=0)
    unmapped_residues: int = Field(ge=0)
    ambiguous_residues: int = Field(ge=0)
    identity_mismatches: int = Field(ge=0)
    mapping_errors: int = Field(ge=0)
    mapping_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    mapping_rate_definition: str
    mapped_residues_with_primary_experimental_support: int = Field(ge=0)
    mapped_residues_with_crystallographic_support: int = Field(ge=0)
    mapped_residues_with_mutagenesis_support: int = Field(ge=0)
    mapped_residues_supported_by_at_least_2_articles: int = Field(ge=0)
    counts_by_mapping_status: dict[str, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class MappedResidueSelection(BaseModel):
    """Machine-readable residue selection derived from mapped structure IDs."""

    unique_residue_id: str
    chain_id: str
    residue_number: int
    insertion_code: str | None = None
    pymol_selection: str


class CaseStudyMappingRunResult(BaseModel):
    """Complete result from isolated publication residue mapping."""

    case_study_root: Path
    mapping_root: Path
    mappings: list[PublicationResidueMapping]
    summary: ResidueMappingSummary
    structure_summary: StructureSummaryExport
    selections: list[MappedResidueSelection]


def run_case_study_residue_mapping(
    *,
    config_path: Path,
    settings: AppSettings | None = None,
    generated_at: str | None = None,
    overwrite: bool = False,
) -> CaseStudyMappingRunResult:
    """Map consolidated case-study residues to the configured structure."""

    config = _load_config(config_path)
    case_root = config_path.parent
    mapping_root = case_root / "mapping"
    _prepare_mapping_root(mapping_root, overwrite)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    unique_residues = _load_unique_residues(case_root)
    structure_path = case_root / config.structure_path
    resolved_settings = settings or AppSettings()

    try:
        structure = _parse_structure(config, structure_path)
    except FileNotFoundError:
        structure_summary = StructureSummaryExport(
            requested_pdb=config.requested_pdb,
            structure_file_parsed_successfully=False,
            warnings=["structure_missing"],
        )
        mappings = [_structure_missing_mapping(item) for item in unique_residues]
    except (PocketPlatformError, ValueError) as error:
        structure_summary = StructureSummaryExport(
            requested_pdb=config.requested_pdb,
            structure_file_parsed_successfully=False,
            warnings=[type(error).__name__],
        )
        mappings = [_mapping_error(item, type(error).__name__) for item in unique_residues]
    else:
        structure_summary = _structure_summary(config, structure)
        mappings = _map_unique_residues(
            config=config,
            unique_residues=unique_residues,
            structure=structure,
            settings=resolved_settings,
        )

    summary = _summary(config, mappings, timestamp)
    selections = _mapped_selections(mappings)
    _write_json(mapping_root / "residue_mapping.json", {"mappings": mappings})
    _write_mapping_csv(mapping_root / "residue_mapping.csv", mappings)
    _write_unmapped_csv(mapping_root / "unmapped_residues.csv", mappings)
    _write_json(mapping_root / "mapping_summary.json", summary)
    _write_json(mapping_root / "structure_summary.json", structure_summary)
    _write_json(mapping_root / "mapped_residue_selections.json", {"selections": selections})
    return CaseStudyMappingRunResult(
        case_study_root=case_root,
        mapping_root=mapping_root,
        mappings=mappings,
        summary=summary,
        structure_summary=structure_summary,
        selections=selections,
    )


def _map_unique_residues(
    *,
    config: PublicationCaseStudyConfig,
    unique_residues: list[UniqueResidueEvidence],
    structure: StructureParseResult,
    settings: AppSettings,
) -> list[PublicationResidueMapping]:
    mentions = [_mention_from_unique(item) for item in unique_residues]
    result = SequenceMapper(settings.sequence_mapping).map_residues(
        requested_target=config.target_config.target_name,
        refined_mentions=mentions,
        structure=structure,
        target_sequence=config.target_config.target_sequence,
        target_sequence_id=config.target_config.target_sequence_id,
    )
    mappings_by_id = {
        mapping.source_mention.mention_id: mapping
        for mapping in result.mapping_result.residue_mappings
    }
    attempts_by_id: dict[str, list[str]] = {}
    for attempt in result.residue_attempts:
        attempts_by_id.setdefault(attempt.mention_id, []).append(attempt.reason)
    return [
        _publication_mapping(
            item,
            sequence_mapping=result,
            resolved_mapping=mappings_by_id.get(item.unique_residue_id),
            attempt_reasons=attempts_by_id.get(item.unique_residue_id, []),
        )
        for item in unique_residues
    ]


def _publication_mapping(
    residue: UniqueResidueEvidence,
    *,
    sequence_mapping: SequenceMappingResult,
    resolved_mapping: Any | None,
    attempt_reasons: list[str],
) -> PublicationResidueMapping:
    base = _base_mapping(residue)
    warnings = sorted(set(attempt_reasons))
    if resolved_mapping is None:
        return base.model_copy(
            update={
                "mapping_status": "unmapped",
                "mapping_warnings": warnings or ["unmatched_residue"],
            }
        )
    candidates = [
        _candidate_export(candidate, sequence_mapping)
        for candidate in resolved_mapping.candidates
    ]
    if resolved_mapping.is_ambiguous:
        return base.model_copy(
            update={
                "mapping_status": "ambiguous",
                "ambiguity_flag": True,
                "candidate_mappings": candidates,
                "mapping_warnings": sorted(
                    set([resolved_mapping.ambiguity_reason or "ambiguous_mapping", *warnings])
                ),
            }
        )
    selected = resolved_mapping.selected_candidate or resolved_mapping.candidates[0]
    mapped = selected.mapped_residue
    agreement = (
        mapped.residue_name.upper() == residue.residue_name.upper()
    )
    status: MappingStatus = "mapped" if agreement else "identity_mismatch"
    return base.model_copy(
        update={
            "mapping_status": status,
            "mapped_chain": mapped.chain_id,
            "mapped_pdb_residue_name": mapped.residue_name,
            "mapped_pdb_residue_number": mapped.residue_number,
            "insertion_code": mapped.insertion_code,
            "mapped_normalized_label": _mapped_label(mapped),
            "residue_identity_agreement": agreement,
            "mapping_method": selected.method,
            "sequence_alignment_position": _alignment_position(selected, sequence_mapping),
            "mapping_confidence": selected.confidence,
            "candidate_mappings": candidates,
            "mapping_warnings": warnings,
        }
    )


def _candidate_export(
    candidate: Any,
    sequence_mapping: SequenceMappingResult,
) -> CandidateMappingExport:
    mapped = candidate.mapped_residue
    return CandidateMappingExport(
        chain_id=mapped.chain_id,
        residue_name=mapped.residue_name,
        residue_number=mapped.residue_number,
        insertion_code=mapped.insertion_code,
        normalized_label=_mapped_label(mapped),
        method=candidate.method,
        confidence=candidate.confidence,
        sequence_alignment_position=_alignment_position(candidate, sequence_mapping),
    )


def _alignment_position(candidate: Any, sequence_mapping: SequenceMappingResult) -> int | None:
    chain_id = candidate.mapped_residue.chain_id
    literature_position = candidate.source_mention.residue.residue_number
    correspondence = next(
        (
            item
            for item in sequence_mapping.correspondence_table
            if item.query_position == literature_position
            and any(audit.chain_id == chain_id for audit in sequence_mapping.chain_audits)
        ),
        None,
    )
    return correspondence.chain_sequence_position if correspondence else None


def _mention_from_unique(residue: UniqueResidueEvidence) -> ExtractedResidueMention:
    first_record = residue.evidence_records[0] if residue.evidence_records else None
    return ExtractedResidueMention(
        mention_id=residue.unique_residue_id,
        residue=ResidueIdentity(
            residue_name=residue.residue_name,
            residue_number=residue.residue_number,
        ),
        source_notation=residue.normalized_label,
        attributed_target=residue.target_id,
        confidence=max((record.confidence for record in residue.evidence_records), default=0.5),
        evidence=EvidenceSpan(
            text=first_record.source_text if first_record else residue.normalized_label,
            source_id=first_record.article_id if first_record else residue.unique_residue_id,
            section_title=first_record.section_title if first_record else None,
        ),
    )


def _base_mapping(residue: UniqueResidueEvidence) -> PublicationResidueMapping:
    return PublicationResidueMapping(
        unique_residue_id=residue.unique_residue_id,
        literature_residue_name=residue.residue_name,
        literature_residue_number=residue.residue_number,
        normalized_literature_label=residue.normalized_label,
        supporting_article_count=residue.supporting_article_count,
        support_category=residue.support_category,
        source_unique_residue=residue,
        mapping_status="unmapped",
    )


def _structure_missing_mapping(residue: UniqueResidueEvidence) -> PublicationResidueMapping:
    return _base_mapping(residue).model_copy(
        update={
            "mapping_status": "structure_missing",
            "mapping_warnings": ["structure_missing"],
        }
    )


def _mapping_error(
    residue: UniqueResidueEvidence,
    reason: str,
) -> PublicationResidueMapping:
    return _base_mapping(residue).model_copy(
        update={
            "mapping_status": "mapping_error",
            "mapping_warnings": [reason],
        }
    )


def _parse_structure(
    config: PublicationCaseStudyConfig,
    structure_path: Path,
) -> StructureParseResult:
    if not structure_path.exists():
        raise FileNotFoundError(structure_path)
    suffix = structure_path.suffix.lower()
    artifact_type = "pdb" if suffix == ".pdb" else "mmcif"
    artifact = FileArtifact(
        path=Path(config.structure_path),
        artifact_type=artifact_type,
        provenance=f"publication case-study structure {config.requested_pdb}",
        artifact_id=f"publication:{config.case_study_id}:structure",
        sha256=sha256_bytes(structure_path.read_bytes()),
    )
    return parse_structure_file(structure_path, artifact)


def _structure_summary(
    config: PublicationCaseStudyConfig,
    structure: StructureParseResult,
) -> StructureSummaryExport:
    residues_by_chain: dict[str, list[int]] = {}
    insertions: list[dict[str, int | str | None]] = []
    for residue in structure.summary.residues:
        chain_id = residue.identity.chain_id or ""
        residues_by_chain.setdefault(chain_id, []).append(residue.identity.residue_number)
        if residue.identity.insertion_code:
            insertions.append(
                {
                    "chain_id": chain_id,
                    "residue_number": residue.identity.residue_number,
                    "insertion_code": residue.identity.insertion_code,
                }
            )
    return StructureSummaryExport(
        requested_pdb=config.requested_pdb,
        structure_file_parsed_successfully=True,
        available_protein_chains=[chain.chain_id for chain in structure.summary.chains],
        sequence_length_by_chain={
            chain.chain_id: len(chain.sequence) for chain in structure.summary.chains
        },
        hetero_residues_detected=[
            {
                "residue_name": hetero.residue_name,
                "chain_id": hetero.chain_id,
                "residue_number": hetero.residue_number,
                "role": hetero.role,
            }
            for hetero in structure.summary.hetero_compounds
        ],
        missing_residue_gaps=_numbering_gaps(residues_by_chain),
        insertion_codes_present=insertions,
        warnings=[warning.code for warning in structure.warnings],
    )


def _numbering_gaps(residues_by_chain: dict[str, list[int]]) -> list[dict[str, int | str | None]]:
    gaps: list[dict[str, int | str | None]] = []
    for chain_id, numbers in sorted(residues_by_chain.items()):
        unique_numbers = sorted(set(numbers))
        for previous, current in zip(unique_numbers, unique_numbers[1:], strict=False):
            if current - previous > 1:
                gaps.append(
                    {
                        "chain_id": chain_id,
                        "after_residue_number": previous,
                        "before_residue_number": current,
                        "missing_count": current - previous - 1,
                    }
                )
    return gaps


def _summary(
    config: PublicationCaseStudyConfig,
    mappings: list[PublicationResidueMapping],
    generated_at: str,
) -> ResidueMappingSummary:
    counts = Counter(mapping.mapping_status for mapping in mappings)
    mapped = counts.get("mapped", 0)
    denominator = len(mappings)
    return ResidueMappingSummary(
        target_id=config.case_study_id,
        generated_at=generated_at,
        total_unique_literature_residues=len(mappings),
        mapped_residues=mapped,
        unmapped_residues=counts.get("unmapped", 0) + counts.get("structure_missing", 0),
        ambiguous_residues=counts.get("ambiguous", 0),
        identity_mismatches=counts.get("identity_mismatch", 0),
        mapping_errors=counts.get("mapping_error", 0),
        mapping_rate=(mapped / denominator if denominator else None),
        mapping_rate_definition=(
            "mapped unique literature residues / total mappable unique literature residues"
        ),
        mapped_residues_with_primary_experimental_support=sum(
            1
            for item in mappings
            if item.mapping_status == "mapped"
            and item.source_unique_residue.support_category in {"primary_experimental", "mixed"}
        ),
        mapped_residues_with_crystallographic_support=sum(
            1
            for item in mappings
            if item.mapping_status == "mapped"
            and item.source_unique_residue.crystallographic_support
        ),
        mapped_residues_with_mutagenesis_support=sum(
            1
            for item in mappings
            if item.mapping_status == "mapped" and item.source_unique_residue.mutagenesis_support
        ),
        mapped_residues_supported_by_at_least_2_articles=sum(
            1
            for item in mappings
            if item.mapping_status == "mapped" and item.supporting_article_count >= 2
        ),
        counts_by_mapping_status=dict(sorted(counts.items())),
        warnings=[],
    )


def _mapped_selections(mappings: list[PublicationResidueMapping]) -> list[MappedResidueSelection]:
    selections: list[MappedResidueSelection] = []
    for mapping in mappings:
        if mapping.mapping_status != "mapped" or not mapping.mapped_chain:
            continue
        if mapping.mapped_pdb_residue_number is None:
            continue
        residue_selector = str(mapping.mapped_pdb_residue_number)
        if mapping.insertion_code:
            residue_selector = f"{residue_selector}{mapping.insertion_code}"
        selections.append(
            MappedResidueSelection(
                unique_residue_id=mapping.unique_residue_id,
                chain_id=mapping.mapped_chain,
                residue_number=mapping.mapped_pdb_residue_number,
                insertion_code=mapping.insertion_code,
                pymol_selection=f"chain {mapping.mapped_chain} and resi {residue_selector}",
            )
        )
    return selections


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        msg = f"could not load case-study config: {path}"
        raise CaseStudyResidueMappingError(msg) from error


def _load_unique_residues(case_root: Path) -> list[UniqueResidueEvidence]:
    path = case_root / "evidence" / "unique_residue_evidence.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CaseStudyResidueMappingError("could not load unique residue evidence") from error
    raw = payload.get("unique_residues") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise CaseStudyResidueMappingError("unique residue evidence must contain unique_residues")
    return [UniqueResidueEvidence.model_validate(item) for item in raw]


def _prepare_mapping_root(mapping_root: Path, overwrite: bool) -> None:
    paths = [
        mapping_root / "residue_mapping.json",
        mapping_root / "residue_mapping.csv",
        mapping_root / "unmapped_residues.csv",
        mapping_root / "mapping_summary.json",
        mapping_root / "structure_summary.json",
        mapping_root / "mapped_residue_selections.json",
    ]
    existing = [path for path in paths if path.exists()]
    if existing and not overwrite:
        raise CaseStudyResidueMappingError("mapping outputs already exist")
    if overwrite:
        for path in existing:
            path.unlink()
    mapping_root.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, payload: BaseModel | dict[str, Any]) -> None:
    if isinstance(payload, BaseModel):
        data = payload.model_dump(mode="json")
    else:
        data = {
            key: [
                item.model_dump(mode="json") if isinstance(item, BaseModel) else item
                for item in value
            ]
            if isinstance(value, list)
            else value
            for key, value in payload.items()
        }
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if _looks_absolute(text):
        raise CaseStudyResidueMappingError("refusing to write absolute paths")
    _atomic_write_text(path, text)


def _write_mapping_csv(path: Path, mappings: list[PublicationResidueMapping]) -> None:
    rows = [
        {
            "unique_residue_id": item.unique_residue_id,
            "literature_residue_name": item.literature_residue_name,
            "literature_residue_number": item.literature_residue_number,
            "normalized_literature_label": item.normalized_literature_label,
            "supporting_article_count": item.supporting_article_count,
            "support_category": item.support_category,
            "mapping_status": item.mapping_status,
            "mapped_chain": item.mapped_chain or "",
            "mapped_pdb_residue_name": item.mapped_pdb_residue_name or "",
            "mapped_pdb_residue_number": item.mapped_pdb_residue_number or "",
            "insertion_code": item.insertion_code or "",
            "mapped_normalized_label": item.mapped_normalized_label or "",
            "residue_identity_agreement": _bool_or_empty(item.residue_identity_agreement),
            "mapping_method": item.mapping_method or "",
            "sequence_alignment_position": item.sequence_alignment_position or "",
            "mapping_confidence": (
                f"{item.mapping_confidence:.3f}" if item.mapping_confidence is not None else ""
            ),
            "ambiguity_flag": _bool(item.ambiguity_flag),
            "candidate_mappings": _candidate_summary(item.candidate_mappings),
            "mapping_warnings": ";".join(item.mapping_warnings),
        }
        for item in mappings
    ]
    _write_csv(path, CSV_COLUMNS, rows)


def _write_unmapped_csv(path: Path, mappings: list[PublicationResidueMapping]) -> None:
    rows = [
        {
            "unique_residue_id": item.unique_residue_id,
            "normalized_literature_label": item.normalized_literature_label,
            "supporting_article_count": item.supporting_article_count,
            "support_category": item.support_category,
            "mapping_status": item.mapping_status,
            "reason": ";".join(item.mapping_warnings),
            "mapping_warnings": ";".join(item.mapping_warnings),
        }
        for item in mappings
        if item.mapping_status != "mapped"
    ]
    _write_csv(path, UNMAPPED_COLUMNS, rows)


def _write_csv(path: Path, fieldnames: list[str], rows: Sequence[Mapping[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        text = temporary_path.read_text(encoding="utf-8")
        if _looks_absolute(text):
            raise CaseStudyResidueMappingError("refusing to write absolute paths")
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _mapped_label(identity: ResidueIdentity) -> str:
    return f"{identity.residue_name}{identity.residue_number}{identity.insertion_code or ''}"


def _candidate_summary(candidates: list[CandidateMappingExport]) -> str:
    return ";".join(
        f"{candidate.chain_id}:{candidate.normalized_label}" for candidate in candidates
    )


def _bool(value: bool) -> str:
    return "true" if value else "false"


def _bool_or_empty(value: bool | None) -> str:
    if value is None:
        return ""
    return _bool(value)


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    drive_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return normalized.startswith("/") or any(
        f"{letter}:/" in normalized for letter in drive_letters
    )
