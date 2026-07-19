from pocket_platform.config import SpatialClusteringSettings
from pocket_platform.mapping.spatial_clustering import SpatialClusterer
from pocket_platform.schemas.common import (
    AtomCoordinate,
    EvidenceSpan,
    FileArtifact,
    ResidueIdentity,
)
from pocket_platform.schemas.literature import ExtractedLiteraturePocket, ExtractedResidueMention
from pocket_platform.schemas.mapping import (
    CandidateResidueMapping,
    MappingResult,
    ResolvedResidueMapping,
    SequenceAlignmentSummary,
)
from pocket_platform.schemas.structure import (
    ChainSequence,
    ProteinStructureSummary,
    StructureMetadata,
)
from pocket_platform.structure.parser import ParsedResidueRecord, StructureParseResult


def test_monomeric_pocket_clusters_and_matches_literature_pocket() -> None:
    mentions = [mention("m1", "LYS", 1), mention("m2", "ASP", 2)]
    result = clusterer().cluster(
        mapping_result=mapping_result(
            [
                candidate(mentions[0], "A", "LYS", 1),
                candidate(mentions[1], "A", "ASP", 2),
            ]
        ),
        structure=parse_result(
            [
                record("A", "LYS", 1, centroid=(0.0, 0.0, 0.0)),
                record("A", "ASP", 2, centroid=(1.0, 0.0, 0.0)),
            ]
        ),
        literature_pockets=[pocket("p1", mentions)],
    )

    assert len(result.accepted_clusters) == 1
    audit = result.accepted_clusters[0]
    assert audit.metrics[0].residue_recall == 1.0
    assert audit.metrics[0].candidate_precision == 1.0
    assert audit.metrics[0].jaccard_similarity == 1.0
    assert audit.metrics[0].chain_count == 1
    assert audit.cluster.is_interface_cluster is False
    assert result.mapping_result.spatial_clusters[0].cluster_id == "spatial_cluster_1"


def test_identical_homomer_pockets_preserve_equivalent_spatial_clusters() -> None:
    mentions = [mention("m1", "LYS", 1), mention("m2", "ASP", 2)]
    candidates = [
        candidate(mentions[0], "A", "LYS", 1),
        candidate(mentions[1], "A", "ASP", 2),
        candidate(mentions[0], "B", "LYS", 1),
        candidate(mentions[1], "B", "ASP", 2),
    ]

    result = clusterer().cluster(
        mapping_result=mapping_result(candidates),
        structure=parse_result(
            [
                record("A", "LYS", 1, centroid=(0.0, 0.0, 0.0)),
                record("A", "ASP", 2, centroid=(1.0, 0.0, 0.0)),
                record("B", "LYS", 1, centroid=(30.0, 0.0, 0.0)),
                record("B", "ASP", 2, centroid=(31.0, 0.0, 0.0)),
            ]
        ),
        literature_pockets=[pocket("p1", mentions)],
    )

    assert len(result.accepted_clusters) == 2
    assert result.mapping_result.interface_mappings[0].is_resolved is False
    assert result.ambiguity_reasons


def test_inter_chain_pocket_is_flagged_as_interface_cluster() -> None:
    mentions = [mention("m1", "LYS", 1), mention("m2", "ASP", 2)]
    result = clusterer().cluster(
        mapping_result=mapping_result(
            [
                candidate(mentions[0], "A", "LYS", 1),
                candidate(mentions[1], "B", "ASP", 2),
            ]
        ),
        structure=parse_result(
            [
                record("A", "LYS", 1, centroid=(0.0, 0.0, 0.0)),
                record("B", "ASP", 2, centroid=(1.0, 0.0, 0.0)),
            ]
        ),
        literature_pockets=[pocket("p1", mentions)],
    )

    cluster = result.accepted_clusters[0].cluster
    assert cluster.is_interface_cluster is True
    assert cluster.chain_ids == ["A", "B"]
    assert result.mapping_result.interface_mappings[0].participating_chains == ["A", "B"]


def test_two_nearby_but_distinct_pockets_remain_separate_when_outside_bandwidth() -> None:
    p1_mentions = [mention("m1", "LYS", 1), mention("m2", "ASP", 2)]
    p2_mentions = [mention("m3", "GLU", 3), mention("m4", "ARG", 4)]
    result = clusterer(bandwidth=2.0).cluster(
        mapping_result=mapping_result(
            [
                candidate(p1_mentions[0], "A", "LYS", 1),
                candidate(p1_mentions[1], "A", "ASP", 2),
                candidate(p2_mentions[0], "A", "GLU", 3),
                candidate(p2_mentions[1], "A", "ARG", 4),
            ]
        ),
        structure=parse_result(
            [
                record("A", "LYS", 1, centroid=(0.0, 0.0, 0.0)),
                record("A", "ASP", 2, centroid=(1.0, 0.0, 0.0)),
                record("A", "GLU", 3, centroid=(8.0, 0.0, 0.0)),
                record("A", "ARG", 4, centroid=(9.0, 0.0, 0.0)),
            ]
        ),
        literature_pockets=[pocket("p1", p1_mentions), pocket("p2", p2_mentions)],
    )

    assert [audit.cluster.cluster_id for audit in result.accepted_clusters] == [
        "spatial_cluster_1",
        "spatial_cluster_2",
    ]
    assert len(result.accepted_clusters) == 2


def test_incomplete_residue_list_can_match_with_partial_recall() -> None:
    mentions = [mention("m1", "LYS", 1), mention("m2", "ASP", 2), mention("m3", "GLU", 3)]
    result = clusterer(threshold=0.5).cluster(
        mapping_result=mapping_result(
            [
                candidate(mentions[0], "A", "LYS", 1),
                candidate(mentions[1], "A", "ASP", 2),
            ]
        ),
        structure=parse_result(
            [
                record("A", "LYS", 1, centroid=(0.0, 0.0, 0.0)),
                record("A", "ASP", 2, centroid=(1.0, 0.0, 0.0)),
            ]
        ),
        literature_pockets=[pocket("p1", mentions)],
    )

    audit = result.accepted_clusters[0]
    assert audit.metrics[0].residue_recall == 2 / 3
    assert "m3" in audit.unmatched_literature_residue_ids


def test_one_residue_with_multiple_chain_candidates_does_not_force_unique_resolution() -> None:
    source = mention("m1", "LYS", 1)
    result = clusterer(min_size=1).cluster(
        mapping_result=MappingResult(
            residue_mappings=[
                ResolvedResidueMapping(
                    source_mention=source,
                    candidates=[
                        candidate(source, "A", "LYS", 1),
                        candidate(source, "B", "LYS", 1),
                    ],
                    is_ambiguous=True,
                    ambiguity_reason="multiple compatible chain mappings",
                )
            ]
        ),
        structure=parse_result(
            [
                record("A", "LYS", 1, centroid=(0.0, 0.0, 0.0)),
                record("B", "LYS", 1, centroid=(20.0, 0.0, 0.0)),
            ]
        ),
        literature_pockets=[pocket("p1", [source])],
    )

    assert len(result.accepted_clusters) == 2
    assert result.mapping_result.interface_mappings[0].is_resolved is False


def test_cluster_below_minimum_size_is_rejected() -> None:
    source = mention("m1", "LYS", 1)
    result = clusterer(min_size=2).cluster(
        mapping_result=mapping_result([candidate(source, "A", "LYS", 1)]),
        structure=parse_result([record("A", "LYS", 1, centroid=(0.0, 0.0, 0.0))]),
        literature_pockets=[pocket("p1", [source])],
    )

    assert not result.accepted_clusters
    assert result.rejected_clusters[0].reason == "cluster_below_minimum_size"


def test_no_valid_cluster_reports_warning() -> None:
    source = mention("m1", "LYS", 1)
    result = clusterer().cluster(
        mapping_result=mapping_result([candidate(source, "A", "LYS", 1)]),
        structure=parse_result([record("A", "LYS", 1)]),
        literature_pockets=[pocket("p1", [source])],
    )

    assert not result.mapping_result.spatial_clusters
    assert result.warnings[0].code == "missing_spatial_coordinate"
    assert any(warning.code == "no_valid_spatial_points" for warning in result.warnings)


def test_c_alpha_fallback_is_recorded_when_centroid_missing() -> None:
    source = mention("m1", "LYS", 1)
    result = clusterer(min_size=1).cluster(
        mapping_result=mapping_result([candidate(source, "A", "LYS", 1)]),
        structure=parse_result([record("A", "LYS", 1, ca=(1.0, 2.0, 3.0))]),
        literature_pockets=[pocket("p1", [source])],
    )

    assert result.accepted_clusters[0].points[0].coordinate_source == "c_alpha_fallback"


def test_deterministic_cluster_ordering() -> None:
    mentions = [mention("m1", "LYS", 1), mention("m2", "ASP", 2)]
    result = clusterer(min_size=1, bandwidth=1.0).cluster(
        mapping_result=mapping_result(
            [
                candidate(mentions[1], "A", "ASP", 2),
                candidate(mentions[0], "A", "LYS", 1),
            ]
        ),
        structure=parse_result(
            [
                record("A", "ASP", 2, centroid=(10.0, 0.0, 0.0)),
                record("A", "LYS", 1, centroid=(0.0, 0.0, 0.0)),
            ]
        ),
        literature_pockets=[pocket("p1", [mentions[0]]), pocket("p2", [mentions[1]])],
    )

    assert result.accepted_clusters[0].cluster.centroid is not None
    assert result.accepted_clusters[0].cluster.centroid.x == 0.0
    assert result.accepted_clusters[0].cluster.cluster_id == "spatial_cluster_1"


def clusterer(
    *,
    bandwidth: float = 4.0,
    threshold: float = 0.5,
    min_size: int = 2,
) -> SpatialClusterer:
    return SpatialClusterer(
        SpatialClusteringSettings(
            meanshift_bandwidth_angstrom=bandwidth,
            cluster_match_threshold=threshold,
            minimum_cluster_size=min_size,
            interface_chain_minimum_count=2,
        )
    )


def mapping_result(candidates: list[CandidateResidueMapping]) -> MappingResult:
    return MappingResult(
        residue_mappings=[
            ResolvedResidueMapping(
                source_mention=item.source_mention,
                candidates=[item],
                selected_candidate=item,
            )
            for item in candidates
        ]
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
            method="test_alignment",
        ),
        confidence=0.9,
        method="sequence_alignment_exact_residue",
    )


def mention(mention_id: str, residue_name: str, residue_number: int) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=mention_id,
        residue=ResidueIdentity(residue_name=residue_name, residue_number=residue_number),
        source_notation=f"{residue_name.title()}{residue_number}",
        attributed_target="TARGET",
        confidence=0.9,
        evidence=EvidenceSpan(
            text=f"{residue_name.title()}{residue_number} contacts ligand.",
            source_id="paper1",
        ),
    )


def pocket(
    pocket_id: str,
    mentions: list[ExtractedResidueMention],
) -> ExtractedLiteraturePocket:
    return ExtractedLiteraturePocket(
        pocket_id=pocket_id,
        name=pocket_id,
        evidence=[EvidenceSpan(text=f"{pocket_id} evidence.", source_id="paper1")],
        residue_mentions=mentions,
    )


def parse_result(records: list[ParsedResidueRecord]) -> StructureParseResult:
    return StructureParseResult(
        summary=ProteinStructureSummary(
            metadata=StructureMetadata(
                structure_id="test",
                file_format="pdb",
                source_artifact_id="structure",
            ),
            chains=[
                ChainSequence(chain_id=chain_id, sequence="")
                for chain_id in sorted({r.identity.chain_id or "" for r in records})
            ],
            residues=[],
        ),
        source_artifact=FileArtifact(
            path="input/test.pdb",
            artifact_type="pdb",
            provenance="test",
            artifact_id="structure",
        ),
        model_ids=["1"],
        residue_records=records,
    )


def record(
    chain_id: str,
    residue_name: str,
    residue_number: int,
    *,
    centroid: tuple[float, float, float] | None = None,
    ca: tuple[float, float, float] | None = None,
) -> ParsedResidueRecord:
    return ParsedResidueRecord(
        model_id="1",
        identity=ResidueIdentity(
            residue_name=residue_name,
            residue_number=residue_number,
            chain_id=chain_id,
        ),
        centroid_coordinate=coord(*centroid) if centroid else None,
        ca_coordinate=coord(*ca) if ca else None,
        original_numbering=str(residue_number),
    )


def coord(x: float, y: float, z: float) -> AtomCoordinate:
    return AtomCoordinate(x=x, y=y, z=z)
