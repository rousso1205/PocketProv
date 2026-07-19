from pocket_platform.grid.convex_hull import filter_points_by_convex_hull
from pocket_platform.schemas.common import AtomCoordinate
from pocket_platform.schemas.grid import GridPoint


def test_convex_hull_inclusion_and_exclusion() -> None:
    result = filter_points_by_convex_hull(
        points=[
            point(0.1, 0.1, 0.1),
            point(2.0, 2.0, 2.0),
        ],
        hull_atoms=[
            atom(0.0, 0.0, 0.0),
            atom(1.0, 0.0, 0.0),
            atom(0.0, 1.0, 0.0),
            atom(0.0, 0.0, 1.0),
        ],
    )

    assert len(result.retained_points) == 1
    assert result.removed_count == 1
    assert result.fallback_used is False


def test_insufficient_hull_atoms_warns_and_preserves_points() -> None:
    points = [point(0.0, 0.0, 0.0)]
    result = filter_points_by_convex_hull(
        points=points,
        hull_atoms=[atom(0.0, 0.0, 0.0), atom(1.0, 0.0, 0.0), atom(0.0, 1.0, 0.0)],
    )

    assert result.retained_points == points
    assert result.removed_count == 0
    assert result.fallback_used is True
    assert result.warnings[0].code == "insufficient_convex_hull_atoms"


def test_coplanar_hull_input_warns_and_preserves_points() -> None:
    points = [point(0.0, 0.0, 0.0)]
    result = filter_points_by_convex_hull(
        points=points,
        hull_atoms=[
            atom(0.0, 0.0, 0.0),
            atom(1.0, 0.0, 0.0),
            atom(0.0, 1.0, 0.0),
            atom(1.0, 1.0, 0.0),
        ],
    )

    assert result.retained_points == points
    assert result.fallback_used is True
    assert result.warnings[0].code == "convex_hull_failed"


def point(x: float, y: float, z: float) -> GridPoint:
    return GridPoint(coordinate=AtomCoordinate(x=x, y=y, z=z))


def atom(x: float, y: float, z: float) -> AtomCoordinate:
    return AtomCoordinate(x=x, y=y, z=z, element="C")
