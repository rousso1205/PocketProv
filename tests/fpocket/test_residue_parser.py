import pytest

from pocket_platform.exceptions import MalformedFpocketOutputError
from pocket_platform.fpocket.residue_parser import deduplicate_residues, parse_atom_record


def test_parse_atom_record_preserves_chain_residue_and_insertion_code() -> None:
    record = parse_atom_record(
        "ATOM      3  OD1 ASP A 133A      4.000   5.000   6.000  1.00 20.00           O",
        source="pocket1_atm.pdb",
        line_number=1,
    )

    assert record.residue.chain_id == "A"
    assert record.residue.residue_name == "ASP"
    assert record.residue.residue_number == 133
    assert record.residue.insertion_code == "A"
    assert record.coordinate.x == 4.0


def test_parse_atom_record_preserves_blank_chain() -> None:
    record = parse_atom_record(
        "ATOM      4  CA  GLY     7       7.000   8.000   9.000  1.00 20.00           C",
        source="pocket1_atm.pdb",
        line_number=1,
    )

    assert record.residue.chain_id == ""
    assert record.residue.residue_name == "GLY"
    assert record.residue.residue_number == 7


def test_parse_pqr_radius_from_tail() -> None:
    record = parse_atom_record(
        "ATOM      1  AP  STP A   1       1.000   2.000   3.000  0.00 1.40",
        source="pocket1_vert.pqr",
        line_number=1,
    )

    assert record.radius_angstrom == 1.4


def test_deduplicate_residues_uses_full_identity() -> None:
    first = parse_atom_record(
        "ATOM      1  NZ  LYS A  85       1.000   2.000   3.000  1.00 20.00           N",
        source="pocket1_atm.pdb",
        line_number=1,
    )
    duplicate = parse_atom_record(
        "ATOM      2  CE  LYS A  85       1.500   2.000   3.000  1.00 20.00           C",
        source="pocket1_atm.pdb",
        line_number=2,
    )

    residues = deduplicate_residues([first, duplicate])

    assert len(residues) == 1
    assert residues[0].residue_name == "LYS"


def test_malformed_atom_record_raises_typed_error() -> None:
    with pytest.raises(MalformedFpocketOutputError):
        parse_atom_record("ATOM      bad", source="bad.pdb", line_number=1)
