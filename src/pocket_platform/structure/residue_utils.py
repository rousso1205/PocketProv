"""Residue classification and coordinate helpers for parsed protein structures."""

from __future__ import annotations

import math

from pocket_platform.exceptions import SchemaValidationError
from pocket_platform.schemas.common import AtomCoordinate

STANDARD_AMINO_ACID_CODES: dict[str, str] = {
    "ALA": "A",
    "ARG": "R",
    "ASN": "N",
    "ASP": "D",
    "CYS": "C",
    "GLN": "Q",
    "GLU": "E",
    "GLY": "G",
    "HIS": "H",
    "ILE": "I",
    "LEU": "L",
    "LYS": "K",
    "MET": "M",
    "PHE": "F",
    "PRO": "P",
    "SER": "S",
    "THR": "T",
    "TRP": "W",
    "TYR": "Y",
    "VAL": "V",
}

MODIFIED_AMINO_ACID_CODES: dict[str, str] = {
    "MSE": "M",
    "SEC": "U",
    "PYL": "O",
    "SEP": "S",
    "TPO": "T",
    "PTR": "Y",
    "CSO": "C",
    "HYP": "P",
}

WATER_NAMES: set[str] = {"HOH", "WAT", "H2O", "DOD"}
ION_NAMES: set[str] = {
    "AL",
    "BA",
    "BR",
    "CA",
    "CD",
    "CL",
    "CO",
    "CU",
    "FE",
    "HG",
    "IOD",
    "K",
    "LI",
    "MG",
    "MN",
    "NA",
    "NI",
    "ZN",
}
BACKBONE_ATOMS: set[str] = {"N", "CA", "C", "O"}


def normalize_residue_name(residue_name: str) -> str:
    """Return the canonical uppercase residue or compound name used for classification."""

    return residue_name.strip().upper()


def is_standard_amino_acid(residue_name: str) -> bool:
    """Return whether a residue name is one of the 20 standard amino acids."""

    return normalize_residue_name(residue_name) in STANDARD_AMINO_ACID_CODES


def is_modified_amino_acid(residue_name: str) -> bool:
    """Return whether a residue name is a supported modified amino acid."""

    return normalize_residue_name(residue_name) in MODIFIED_AMINO_ACID_CODES


def is_protein_residue(residue_name: str) -> bool:
    """Return whether a residue should be treated as protein sequence material."""

    return is_standard_amino_acid(residue_name) or is_modified_amino_acid(residue_name)


def one_letter_code(residue_name: str) -> str:
    """Return a one-letter sequence code for standard or explicitly supported residues."""

    normalized = normalize_residue_name(residue_name)
    if normalized in STANDARD_AMINO_ACID_CODES:
        return STANDARD_AMINO_ACID_CODES[normalized]
    if normalized in MODIFIED_AMINO_ACID_CODES:
        return MODIFIED_AMINO_ACID_CODES[normalized]
    return "X"


def is_water(residue_name: str) -> bool:
    """Return whether a hetero compound is crystallographic water."""

    return normalize_residue_name(residue_name) in WATER_NAMES


def is_ion(residue_name: str, atom_count: int) -> bool:
    """Return whether a hetero compound is best classified as an ion."""

    return atom_count == 1 and normalize_residue_name(residue_name) in ION_NAMES


def hetero_role(residue_name: str, atom_count: int) -> str:
    """Classify a non-protein residue without using it for pocket ranking."""

    if is_water(residue_name):
        return "water"
    if is_ion(residue_name, atom_count):
        return "ion"
    return "ligand"


def validate_coordinate(x: float, y: float, z: float) -> None:
    """Reject non-finite coordinates before they enter schema models."""

    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
        raise SchemaValidationError("structure contains malformed non-finite coordinates")


def centroid(coordinates: list[AtomCoordinate]) -> AtomCoordinate | None:
    """Calculate the centroid of heavy-atom coordinates in angstrom units."""

    if not coordinates:
        return None
    x = sum(atom.x for atom in coordinates) / len(coordinates)
    y = sum(atom.y for atom in coordinates) / len(coordinates)
    z = sum(atom.z for atom in coordinates) / len(coordinates)
    return AtomCoordinate(x=x, y=y, z=z, element=None, atom_name="centroid")


def has_incomplete_backbone(atom_names: set[str], residue_name: str) -> bool:
    """Return whether a standard amino acid is missing expected backbone atoms."""

    return is_standard_amino_acid(residue_name) and not BACKBONE_ATOMS.issubset(atom_names)
