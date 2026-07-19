from pocket_platform.exceptions import SchemaValidationError
from pocket_platform.schemas.common import AtomCoordinate
from pocket_platform.structure.residue_utils import (
    centroid,
    hetero_role,
    is_modified_amino_acid,
    is_protein_residue,
    is_standard_amino_acid,
    one_letter_code,
    validate_coordinate,
)


def test_standard_and_modified_amino_acid_classification() -> None:
    assert is_standard_amino_acid("Lys")
    assert is_protein_residue("ASP")
    assert is_modified_amino_acid("MSE")
    assert is_protein_residue("MSE")
    assert one_letter_code("MSE") == "M"


def test_hetero_roles_distinguish_ligand_water_and_ion() -> None:
    assert hetero_role("ATP", atom_count=12) == "ligand"
    assert hetero_role("HOH", atom_count=1) == "water"
    assert hetero_role("MG", atom_count=1) == "ion"


def test_centroid_uses_heavy_atom_coordinates() -> None:
    result = centroid(
        [
            AtomCoordinate(x=1.0, y=2.0, z=3.0, atom_name="N"),
            AtomCoordinate(x=3.0, y=4.0, z=5.0, atom_name="CA"),
        ]
    )

    assert result is not None
    assert result.x == 2.0
    assert result.y == 3.0
    assert result.z == 4.0
    assert result.atom_name == "centroid"


def test_non_finite_coordinates_are_rejected() -> None:
    try:
        validate_coordinate(float("nan"), 1.0, 2.0)
    except SchemaValidationError as error:
        assert "malformed" in str(error)
    else:  # pragma: no cover
        raise AssertionError("non-finite coordinate was accepted")
