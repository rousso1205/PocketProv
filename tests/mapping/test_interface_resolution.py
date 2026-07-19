from pocket_platform.mapping.interface_resolution import resolve_interface_mappings
from pocket_platform.schemas.common import AtomCoordinate, EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import ExtractedLiteraturePocket, ExtractedResidueMention
from pocket_platform.schemas.mapping import (
    CandidateResidueMapping,
    ResolvedResidueMapping,
    SequenceAlignmentSummary,
    SpatialResidueCluster,
)


def test_interface_resolution_records_matching_interface_chains() -> None:
    source_a = mention("m1", "LYS", 1)
    source_b = mention("m2", "ASP", 2)
    lit_pocket = pocket("p1", [source_a, source_b])
    cluster = spatial_cluster(
        "cluster1",
        [
            candidate(source_a, "A", "LYS", 1),
            candidate(source_b, "B", "ASP", 2),
        ],
    )

    result = resolve_interface_mappings(
        literature_pockets=[lit_pocket],
        accepted_clusters=[cluster],
        ambiguity_reasons=[],
    )

    assert len(result) == 1
    assert result[0].participating_chains == ["A", "B"]
    assert result[0].is_resolved is True
    assert not result[0].warnings


def test_interface_resolution_preserves_equivalent_clusters_without_selection() -> None:
    source = mention("m1", "LYS", 1)
    lit_pocket = pocket("p1", [source])
    first = spatial_cluster("cluster1", [candidate(source, "A", "LYS", 1)])
    second = spatial_cluster("cluster2", [candidate(source, "B", "LYS", 1)])

    result = resolve_interface_mappings(
        literature_pockets=[lit_pocket],
        accepted_clusters=[first, second],
        ambiguity_reasons=[
            "literature pocket p1 matches multiple equivalent spatial clusters: cluster1, cluster2"
        ],
    )

    assert result[0].is_resolved is False
    assert len(result[0].clusters) == 2
    assert any(warning.code == "equivalent_spatial_clusters" for warning in result[0].warnings)


def test_non_interface_cluster_is_not_labeled_as_interface_candidate() -> None:
    source = mention("m1", "LYS", 1)
    lit_pocket = pocket("p1", [source])
    cluster = spatial_cluster("cluster1", [candidate(source, "A", "LYS", 1)])

    result = resolve_interface_mappings(
        literature_pockets=[lit_pocket],
        accepted_clusters=[cluster],
        ambiguity_reasons=[],
    )

    assert result[0].participating_chains == ["A"]
    assert any(warning.code == "not_interface_cluster" for warning in result[0].warnings)


def spatial_cluster(
    cluster_id: str,
    candidates: list[CandidateResidueMapping],
) -> SpatialResidueCluster:
    chain_ids = sorted({candidate.mapped_residue.chain_id or "" for candidate in candidates})
    return SpatialResidueCluster(
        cluster_id=cluster_id,
        mapped_residues=[
            ResolvedResidueMapping(
                source_mention=item.source_mention,
                candidates=[item],
                selected_candidate=item,
            )
            for item in candidates
        ],
        centroid=AtomCoordinate(x=0.0, y=0.0, z=0.0),
        method="test",
        is_interface_cluster=len(chain_ids) > 1,
        chain_ids=chain_ids,
    )


def candidate(
    source: ExtractedResidueMention,
    chain_id: str,
    residue_name: str,
    residue_number: int,
) -> CandidateResidueMapping:
    return CandidateResidueMapping(
        source_mention=source,
        mapped_residue=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id=chain_id,
        ),
        alignment=SequenceAlignmentSummary(
            target_sequence_id="TARGET",
            chain_id=chain_id,
            sequence_identity=1.0,
            coverage=1.0,
            gaps=0,
            method="test",
        ),
        confidence=0.9,
        method="test",
    )


def mention(mention_id: str, residue_name: str, residue_number: int) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=mention_id,
        residue=ResidueIdentity(residue_name=residue_name, residue_number=residue_number),
        source_notation=f"{residue_name.title()}{residue_number}",
        attributed_target="TARGET",
        confidence=0.9,
        evidence=EvidenceSpan(text="evidence", source_id="paper1"),
    )


def pocket(
    pocket_id: str,
    mentions: list[ExtractedResidueMention],
) -> ExtractedLiteraturePocket:
    return ExtractedLiteraturePocket(
        pocket_id=pocket_id,
        name=pocket_id,
        evidence=[EvidenceSpan(text="pocket evidence", source_id="paper1")],
        residue_mentions=mentions,
    )
