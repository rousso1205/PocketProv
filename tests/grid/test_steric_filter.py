import pytest

from pocket_platform.grid.steric_filter import filter_steric_clashes
from pocket_platform.schemas.common import AtomCoordinate
from pocket_platform.schemas.grid import GridPoint


def test_van_der_waals_clash_removal() -> None:
    result = filter_steric_clashes(
        points=[point(0.0, 0.0, 0.0), point(3.0, 0.0, 0.0)],
        protein_atoms=[atom(0.0, 0.0, 0.0, "C")],
        clash_tolerance_angstrom=0.0,
    )

    assert len(result.retained_points) == 1
    assert result.removed_count == 1
    assert result.retained_points[0].coordinate.x == 3.0


def test_clash_tolerance_boundary() -> None:
    boundary = filter_steric_clashes(
        points=[point(1.5, 0.0, 0.0)],
        protein_atoms=[atom(0.0, 0.0, 0.0, "C")],
        clash_tolerance_angstrom=0.2,
    )
    outside = filter_steric_clashes(
        points=[point(1.5001, 0.0, 0.0)],
        protein_atoms=[atom(0.0, 0.0, 0.0, "C")],
        clash_tolerance_angstrom=0.2,
    )

    assert boundary.removed_count == 1
    assert outside.removed_count == 0


def test_negative_clash_tolerance_is_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        filter_steric_clashes(
            points=[point(0.0, 0.0, 0.0)],
            protein_atoms=[atom(0.0, 0.0, 0.0, "C")],
            clash_tolerance_angstrom=-0.1,
        )


def test_no_protein_atoms_warns_and_preserves_points() -> None:
    points = [point(0.0, 0.0, 0.0)]
    result = filter_steric_clashes(
        points=points,
        protein_atoms=[],
        clash_tolerance_angstrom=0.0,
    )

    assert result.retained_points == points
    assert result.warnings[0].code == "no_protein_atoms_for_steric_filter"


def point(x: float, y: float, z: float) -> GridPoint:
    return GridPoint(coordinate=AtomCoordinate(x=x, y=y, z=z))


def atom(x: float, y: float, z: float, element: str) -> AtomCoordinate:
    return AtomCoordinate(x=x, y=y, z=z, element=element)
