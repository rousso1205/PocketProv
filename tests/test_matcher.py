import numpy as np

from binding_pocket.models import (
    CandidatePocket,
    ParsedStructure,
    ResidueMappingRecord,
    ResidueMention,
    StructureResidue,
)
from binding_pocket.pockets.matcher import rank_pockets, rank_pockets_from_mapping
from binding_pocket.pockets.merger import consider_fragment_merges
from binding_pocket.structure.residue_mapper import map_literature_residues, mapped_literature_keys


def residue(name: str, number: int) -> StructureResidue:
    return StructureResidue("A", name, number, "", np.array([float(number), 0.0, 0.0]))


def chain_residue(chain: str, name: str, number: int, x: float) -> StructureResidue:
    return StructureResidue(chain, name, number, "", np.array([x, 0.0, 0.0]))


def test_rank_pockets_prefers_literature_overlap():
    pockets = [
        CandidatePocket(1, [residue("GLY", 10)], np.array([0.0, 0.0, 0.0]), 8.0),
        CandidatePocket(2, [residue("ASP", 32), residue("ASP", 228)], np.array([1.0, 0.0, 0.0]), 8.0),
    ]
    mentions = [
        ResidueMention(residue_name="ASP", residue_number=32, source="paper", evidence="Asp32"),
        ResidueMention(residue_name="ASP", residue_number=228, source="paper", evidence="Asp228"),
    ]

    ranked = rank_pockets(pockets, mentions)

    assert ranked[0].pocket_id == 2
    assert ranked[0].literature_overlap == 1.0


def test_chain_crossing_interface_pocket_marks_ambiguous_mapping():
    structure = ParsedStructure(
        pdb_id="test",
        chains={"A": 1, "B": 1},
        residues=[
            chain_residue("A", "LYS", 85, 0.0),
            chain_residue("B", "LYS", 85, 2.0),
        ],
    )
    mentions = [
        ResidueMention(residue_name="LYS", residue_number=85, source="paper", evidence="Lys85 binding")
    ]

    records = map_literature_residues(mentions, structure)

    assert records[0].unmatched_reason == "ambiguous_chain"
    assert "multiple chains" in records[0].ambiguity


def test_fragmented_pocket_merging_considers_literature_bridge():
    pocket7 = CandidatePocket(
        7,
        [chain_residue("A", "ASN", 64, 0.0), chain_residue("A", "SER", 261, 1.0)],
        np.array([0.5, 0.0, 0.0]),
        4.0,
        component_ids=[7],
    )
    pocket11 = CandidatePocket(
        11,
        [chain_residue("A", "LYS", 85, 8.0), chain_residue("A", "ASP", 133, 9.0)],
        np.array([8.5, 0.0, 0.0]),
        4.0,
        component_ids=[11],
    )
    literature_keys = {("ASN", 64), ("LYS", 85)}

    candidates, considered = consider_fragment_merges([pocket7, pocket11], literature_keys)

    assert considered[0]["components"] == [7, 11]
    assert considered[0]["merged"] is True
    assert any(candidate.component_ids == [7, 11] for candidate in candidates)


def test_cleaned_denominator_uses_mapped_target_residues_only():
    pocket = CandidatePocket(
        1,
        [residue("LYS", 85), residue("ASP", 133), residue("GLY", 1)],
        np.array([80.0, 0.0, 0.0]),
        8.0,
    )
    records = [
        ResidueMappingRecord(
            source_notation="Lys85",
            source_evidence="GSK3B Lys85 binding",
            mapped_chain="A",
            mapped_residue_name="LYS",
            mapped_residue_number=85,
            mapping_method="exact_name_number",
            mapping_confidence=0.9,
        ),
        ResidueMappingRecord(
            source_notation="Asp133",
            source_evidence="GSK3B Asp133 binding",
            mapped_chain="A",
            mapped_residue_name="ASP",
            mapped_residue_number=133,
            mapping_method="exact_name_number",
            mapping_confidence=0.9,
        ),
        ResidueMappingRecord(
            source_notation="Glu64",
            source_evidence="DAPK1 Glu64 binding",
            mapped_chain=None,
            mapped_residue_name=None,
            mapped_residue_number=None,
            mapping_method="not_found",
            mapping_confidence=0.0,
            unmatched_reason="comparison_protein_rejected",
        ),
    ]

    ranked = rank_pockets_from_mapping([pocket], records)

    assert ranked[0].literature_recall == 1.0
    assert round(ranked[0].candidate_precision, 3) == 0.667
    assert round(ranked[0].jaccard_similarity, 3) == 0.667
