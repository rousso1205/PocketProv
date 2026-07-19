import pytest

from pocket_platform.mapping.alignment_utils import align_sequences, normalize_sequence


def test_exact_sequence_alignment_metrics() -> None:
    result = align_sequences("AKD", "AKD")

    assert result.sequence_identity == 1.0
    assert result.query_coverage == 1.0
    assert result.chain_coverage == 1.0
    assert result.conservative_coverage == 1.0
    assert result.gaps == 0
    assert [item.query_position for item in result.correspondences] == [1, 2, 3]


def test_deletion_alignment_leaves_missing_query_position_unmapped() -> None:
    result = align_sequences("AKD", "AD")

    mapped_query_positions = {item.query_position for item in result.correspondences}
    assert 2 not in mapped_query_positions
    assert result.query_coverage == pytest.approx(2 / 3)
    assert result.chain_coverage == 1.0
    assert result.gaps == 1


def test_insertion_alignment_maps_later_query_position_to_later_chain_position() -> None:
    result = align_sequences("AD", "AKD")

    asp = next(item for item in result.correspondences if item.query_position == 2)
    assert asp.chain_sequence_position == 3
    assert result.query_coverage == 1.0
    assert result.chain_coverage == pytest.approx(2 / 3)


def test_normalize_sequence_removes_whitespace_and_uppercases() -> None:
    assert normalize_sequence(" a k\nd ") == "AKD"
