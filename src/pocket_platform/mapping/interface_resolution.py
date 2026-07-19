"""Interface-pocket records from accepted spatial residue clusters."""

from __future__ import annotations

from pocket_platform.schemas.common import WarningRecord
from pocket_platform.schemas.literature import ExtractedLiteraturePocket
from pocket_platform.schemas.mapping import InterfacePocketMapping, SpatialResidueCluster


def resolve_interface_mappings(
    *,
    literature_pockets: list[ExtractedLiteraturePocket],
    accepted_clusters: list[SpatialResidueCluster],
    ambiguity_reasons: list[str],
) -> list[InterfacePocketMapping]:
    """Create interface mapping records without selecting among equivalent clusters."""

    interface_mappings: list[InterfacePocketMapping] = []
    for pocket in literature_pockets:
        matching_clusters = [
            cluster for cluster in accepted_clusters if _cluster_matches_pocket(cluster, pocket)
        ]
        if not matching_clusters:
            continue
        participating_chains = sorted(
            {chain_id for cluster in matching_clusters for chain_id in cluster.chain_ids}
        )
        interface_clusters = [
            cluster for cluster in matching_clusters if cluster.is_interface_cluster
        ]
        warnings = [
            WarningRecord(
                code="equivalent_spatial_clusters",
                message=reason,
                related_id=pocket.pocket_id,
            )
            for reason in ambiguity_reasons
            if pocket.pocket_id in reason
        ]
        interface_mappings.append(
            InterfacePocketMapping(
                literature_pocket=pocket,
                clusters=matching_clusters,
                participating_chains=participating_chains,
                is_resolved=len(matching_clusters) == 1,
                warnings=[
                    *warnings,
                    *(
                        []
                        if interface_clusters
                        else [
                            WarningRecord(
                                code="not_interface_cluster",
                                message=(
                                    "matched spatial cluster does not span the configured "
                                    "minimum number of chains"
                                ),
                                related_id=pocket.pocket_id,
                            )
                        ]
                    ),
                ],
            )
        )
    return interface_mappings


def _cluster_matches_pocket(
    cluster: SpatialResidueCluster,
    pocket: ExtractedLiteraturePocket,
) -> bool:
    pocket_mentions = {mention.mention_id for mention in pocket.residue_mentions}
    cluster_mentions = {
        resolved.source_mention.mention_id for resolved in cluster.mapped_residues
    }
    return bool(pocket_mentions & cluster_mentions)
