"""Residue identity parsing for Fpocket PDB/PQR output files."""

from __future__ import annotations

from dataclasses import dataclass

from pocket_platform.exceptions import MalformedFpocketOutputError
from pocket_platform.schemas.common import AtomCoordinate, ResidueIdentity


@dataclass(frozen=True)
class ParsedAtomRecord:
    """Atom record parsed from a PDB/PQR line emitted by Fpocket."""

    serial: int
    atom_name: str
    residue: ResidueIdentity
    coordinate: AtomCoordinate
    radius_angstrom: float | None = None


def parse_atom_record(line: str, *, source: str, line_number: int) -> ParsedAtomRecord:
    """Parse one ATOM/HETATM PDB/PQR record while preserving residue numbering."""

    record_type = line[:6].strip()
    if record_type not in {"ATOM", "HETATM"}:
        raise MalformedFpocketOutputError(f"{source}:{line_number} is not an atom record")
    if len(line) >= 54:
        try:
            serial = int(line[6:11])
            atom_name = line[12:16].strip()
            residue_name = line[17:20].strip().upper()
            chain_id = line[21].strip()
            residue_number = int(line[22:26])
            insertion_code = line[26].strip() or None
            x = float(line[30:38])
            y = float(line[38:46])
            z = float(line[46:54])
        except ValueError as error:
            raise MalformedFpocketOutputError(
                f"malformed atom coordinate record in {source}:{line_number}"
            ) from error
        radius = _parse_radius_from_tail(line[54:])
        return ParsedAtomRecord(
            serial=serial,
            atom_name=atom_name,
            residue=ResidueIdentity(
                residue_name=residue_name,
                residue_number=residue_number,
                chain_id=chain_id,
                insertion_code=insertion_code,
            ),
            coordinate=AtomCoordinate(x=x, y=y, z=z, atom_name=atom_name),
            radius_angstrom=radius,
        )
    return _parse_whitespace_atom_record(line, source=source, line_number=line_number)


def parse_atom_records(text: str, *, source: str) -> list[ParsedAtomRecord]:
    """Parse all ATOM/HETATM lines from a Fpocket atom or vertex file."""

    records: list[ParsedAtomRecord] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if line.startswith(("ATOM", "HETATM")):
            records.append(parse_atom_record(line, source=source, line_number=line_number))
    return records


def deduplicate_residues(records: list[ParsedAtomRecord]) -> list[ResidueIdentity]:
    """Deduplicate residue identities by chain, name, number, and insertion code."""

    by_key: dict[tuple[str | None, str, int, str | None], ResidueIdentity] = {}
    for record in records:
        residue = record.residue
        key = (
            residue.chain_id,
            residue.residue_name,
            residue.residue_number,
            residue.insertion_code,
        )
        by_key[key] = residue
    return [
        by_key[key]
        for key in sorted(
            by_key,
            key=lambda item: (item[0] or "", item[2], item[3] or "", item[1]),
        )
    ]


def _parse_radius_from_tail(tail: str) -> float | None:
    parts = tail.split()
    if not parts:
        return None
    try:
        value = float(parts[-1])
    except ValueError:
        return None
    return value if value > 0.0 else None


def _parse_whitespace_atom_record(
    line: str,
    *,
    source: str,
    line_number: int,
) -> ParsedAtomRecord:
    parts = line.split()
    if len(parts) < 9:
        raise MalformedFpocketOutputError(f"malformed atom record in {source}:{line_number}")
    try:
        serial = int(parts[1])
        atom_name = parts[2]
        residue_name = parts[3].upper()
        chain_id = parts[4] if parts[4] != "." else ""
        residue_number = int(parts[5])
        x = float(parts[6])
        y = float(parts[7])
        z = float(parts[8])
    except ValueError as error:
        raise MalformedFpocketOutputError(
            f"malformed whitespace atom record in {source}:{line_number}"
        ) from error
    radius = None
    if len(parts) >= 10:
        try:
            parsed_radius = float(parts[-1])
            radius = parsed_radius if parsed_radius > 0.0 else None
        except ValueError:
            radius = None
    return ParsedAtomRecord(
        serial=serial,
        atom_name=atom_name,
        residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id=chain_id,
        ),
        coordinate=AtomCoordinate(x=x, y=y, z=z, atom_name=atom_name),
        radius_angstrom=radius,
    )
