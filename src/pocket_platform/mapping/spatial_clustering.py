"""Spatial clustering of sequence-mapped literature residues."""

from __future__ import annotations

import importlib
import math
from collections import defaultdict

from pydantic import BaseModel, Field

from pocket_platform.config import SpatialClusteringSettings
from pocket_platform.mapping.interface_resolution import resolve_interface_mappings
from pocket_platform.schemas.common import AtomCoordinate, ResidueIdentity, WarningRecord
from pocket_platform.schemas.literature import ExtractedLiteraturePocket
from pocket_platform.schemas.mapping import (
    CandidateResidueMapping,
    MappingResult,
    ResolvedResidueMapping,
    SpatialResidueCluster,
)
from pocket_platform.structure.parser import ParsedResidueRecord, StructureParseResult


class SpatialMappedResiduePoint(BaseModel):
    """One candidate residue mapping with the coordinate used for clustering."""

    point_id: str
    source_mention_id: str
    source_notation: str
    candidate: CandidateResidueMapping
    coordinate: AtomCoordinate
    coordinate_source: str
    mapping_confidence: float = Field(ge=0.0, le=1.0)


class SpatialClusterMetrics(BaseModel):
    """Literature-to-cluster overlap metrics calculated before Fpocket matching."""

    literature_pocket_id: str
    cluster_id: str
    residue_recall: float = Field(ge=0.0, le=1.0)
    candidate_precision: float = Field(ge=0.0, le=1.0)
    jaccard_similarity: float = Field(ge=0.0, le=1.0)
    spatial_compactness: float = Field(ge=0.0)
    chain_count: int = Field(ge=0)
    is_match: bool
    reason: str


class SpatialClusterAudit(BaseModel):
    """Accepted or rejected spatial cluster with candidate points and metrics."""

    cluster: SpatialResidueCluster
    points: list[SpatialMappedResiduePoint]
    metrics: list[SpatialClusterMetrics] = Field(default_factory=list)
    accepted: bool
    reason: str
    unmatched_literature_residue_ids: list[str] = Field(default_factory=list)
    interface_chains: list[str] = Field(default_factory=list)


class SpatialClusteringResult(BaseModel):
    """Complete spatial clustering result without geometric pocket merging."""

    mapping_result: MappingResult
    accepted_clusters: list[SpatialClusterAudit] = Field(default_factory=list)
    rejected_clusters: list[SpatialClusterAudit] = Field(default_factory=list)
    ambiguity_reasons: list[str] = Field(default_factory=list)
    unmatched_literature_residue_ids: list[str] = Field(default_factory=list)
    warnings: list[WarningRecord] = Field(default_factory=list)


class SpatialClusterer:
    """Cluster candidate residue mappings using parsed heavy-atom centroids."""

    def __init__(self, settings: SpatialClusteringSettings) -> None:
        self.settings = settings

    def cluster(
        self,
        *,
        mapping_result: MappingResult,
        structure: StructureParseResult,
        literature_pockets: list[ExtractedLiteraturePocket],
    ) -> SpatialClusteringResult:
        """Build spatial clusters from all candidate residue mappings."""

        points, warnings = _points_from_mapping(mapping_result, structure)
        if not points:
            warning = WarningRecord(
                code="no_valid_spatial_points",
                message="no candidate residue mappings had usable coordinates",
            )
            warnings.append(warning)
            result = mapping_result.model_copy(
                update={"spatial_clusters": [], "interface_mappings": [], "warnings": warnings}
            )
            return SpatialClusteringResult(
                mapping_result=result,
                unmatched_literature_residue_ids=_all_literature_mention_ids(literature_pockets),
                warnings=warnings,
            )

        raw_clusters = _cluster_points(points, self.settings.meanshift_bandwidth_angstrom)
        accepted: list[SpatialClusterAudit] = []
        rejected: list[SpatialClusterAudit] = []
        all_unmatched: set[str] = set()
        ambiguity_reasons: list[str] = []
        for index, cluster_points in enumerate(_sort_clusters(raw_clusters), start=1):
            cluster = _spatial_cluster_from_points(
                cluster_id=f"spatial_cluster_{index}",
                points=cluster_points,
                interface_minimum=self.settings.interface_chain_minimum_count,
            )
            metrics = [
                _metrics_for_pocket(
                    pocket,
                    cluster,
                    cluster_points,
                    self.settings.cluster_match_threshold,
                )
                for pocket in literature_pockets
            ]
            matched_metrics = [metric for metric in metrics if metric.is_match]
            unmatched = _unmatched_ids_for_cluster(literature_pockets, cluster_points)
            all_unmatched.update(unmatched)
            if len(cluster_points) < self.settings.minimum_cluster_size:
                audit = SpatialClusterAudit(
                    cluster=cluster,
                    points=cluster_points,
                    metrics=metrics,
                    accepted=False,
                    reason="cluster_below_minimum_size",
                    unmatched_literature_residue_ids=sorted(unmatched),
                    interface_chains=cluster.chain_ids if cluster.is_interface_cluster else [],
                )
                rejected.append(audit)
            elif matched_metrics:
                audit = SpatialClusterAudit(
                    cluster=cluster,
                    points=cluster_points,
                    metrics=metrics,
                    accepted=True,
                    reason="accepted_literature_cluster_match",
                    unmatched_literature_residue_ids=sorted(unmatched),
                    interface_chains=cluster.chain_ids if cluster.is_interface_cluster else [],
                )
                accepted.append(audit)
            else:
                audit = SpatialClusterAudit(
                    cluster=cluster,
                    points=cluster_points,
                    metrics=metrics,
                    accepted=False,
                    reason="cluster_below_literature_match_threshold",
                    unmatched_literature_residue_ids=sorted(unmatched),
                    interface_chains=cluster.chain_ids if cluster.is_interface_cluster else [],
                )
                rejected.append(audit)

        ambiguity_reasons.extend(_ambiguity_reasons(accepted))
        interface_mappings = resolve_interface_mappings(
            literature_pockets=literature_pockets,
            accepted_clusters=[audit.cluster for audit in accepted],
            ambiguity_reasons=ambiguity_reasons,
        )
        result_warnings = [*mapping_result.warnings, *warnings]
        result = mapping_result.model_copy(
            update={
                "spatial_clusters": [audit.cluster for audit in accepted],
                "interface_mappings": interface_mappings,
                "warnings": result_warnings,
            }
        )
        return SpatialClusteringResult(
            mapping_result=result,
            accepted_clusters=accepted,
            rejected_clusters=rejected,
            ambiguity_reasons=ambiguity_reasons,
            unmatched_literature_residue_ids=sorted(all_unmatched),
            warnings=result_warnings,
        )


def _points_from_mapping(
    mapping_result: MappingResult,
    structure: StructureParseResult,
) -> tuple[list[SpatialMappedResiduePoint], list[WarningRecord]]:
    records = _coordinate_records(structure.residue_records)
    points: list[SpatialMappedResiduePoint] = []
    warnings: list[WarningRecord] = []
    seen: set[str] = set()
    for resolved in mapping_result.residue_mappings:
        for candidate in resolved.candidates:
            key = _candidate_key(candidate)
            if key in seen:
                continue
            seen.add(key)
            record = records.get(_residue_key(candidate.mapped_residue))
            if record is None:
                warnings.append(
                    WarningRecord(
                        code="missing_spatial_coordinate",
                        message=f"mapped residue lacks parser coordinate: {key}",
                        related_id=candidate.source_mention.mention_id,
                    )
                )
                continue
            coordinate, coordinate_source = _coordinate_from_record(record)
            if coordinate is None:
                warnings.append(
                    WarningRecord(
                        code="missing_spatial_coordinate",
                        message=f"mapped residue lacks centroid and C-alpha coordinate: {key}",
                        related_id=candidate.source_mention.mention_id,
                    )
                )
                continue
            points.append(
                SpatialMappedResiduePoint(
                    point_id=key,
                    source_mention_id=candidate.source_mention.mention_id,
                    source_notation=candidate.source_mention.source_notation,
                    candidate=candidate,
                    coordinate=coordinate,
                    coordinate_source=coordinate_source,
                    mapping_confidence=candidate.confidence,
                )
            )
    return points, warnings


def _coordinate_records(
    records: list[ParsedResidueRecord],
) -> dict[tuple[str, int, str | None, str | None], ParsedResidueRecord]:
    return {_residue_key(record.identity): record for record in records}


def _coordinate_from_record(
    record: ParsedResidueRecord,
) -> tuple[AtomCoordinate | None, str]:
    if record.centroid_coordinate is not None:
        return record.centroid_coordinate, "heavy_atom_centroid"
    if record.ca_coordinate is not None:
        return record.ca_coordinate, "c_alpha_fallback"
    return None, "missing"


def _cluster_points(
    points: list[SpatialMappedResiduePoint],
    bandwidth: float,
) -> list[list[SpatialMappedResiduePoint]]:
    if len(points) == 1:
        return [points]
    meanshift_class = importlib.import_module("sklearn.cluster").MeanShift
    coordinates = [[p.coordinate.x, p.coordinate.y, p.coordinate.z] for p in points]
    model = meanshift_class(bandwidth=bandwidth, bin_seeding=False)
    labels = list(model.fit_predict(coordinates))
    clusters: dict[int, list[SpatialMappedResiduePoint]] = defaultdict(list)
    for point, label in zip(points, labels, strict=True):
        clusters[int(label)].append(point)
    return list(clusters.values())


def _sort_clusters(
    clusters: list[list[SpatialMappedResiduePoint]],
) -> list[list[SpatialMappedResiduePoint]]:
    return sorted(clusters, key=lambda items: _sort_key_for_points(items))


def _sort_key_for_points(
    points: list[SpatialMappedResiduePoint],
) -> tuple[float, float, float, str]:
    centroid = _centroid([point.coordinate for point in points])
    first_id = sorted(point.point_id for point in points)[0]
    return (centroid.x, centroid.y, centroid.z, first_id)


def _spatial_cluster_from_points(
    *,
    cluster_id: str,
    points: list[SpatialMappedResiduePoint],
    interface_minimum: int,
) -> SpatialResidueCluster:
    chain_ids = sorted({point.candidate.mapped_residue.chain_id or "" for point in points})
    cluster_centroid = _centroid([point.coordinate for point in points])
    return SpatialResidueCluster(
        cluster_id=cluster_id,
        mapped_residues=[
            ResolvedResidueMapping(
                source_mention=point.candidate.source_mention,
                candidates=[point.candidate],
                selected_candidate=point.candidate,
            )
            for point in sorted(points, key=lambda item: item.point_id)
        ],
        centroid=cluster_centroid,
        method="meanshift_on_mapped_residue_centroids",
        is_interface_cluster=len(chain_ids) >= interface_minimum,
        chain_ids=chain_ids,
    )


def _metrics_for_pocket(
    pocket: ExtractedLiteraturePocket,
    cluster: SpatialResidueCluster,
    points: list[SpatialMappedResiduePoint],
    threshold: float,
) -> SpatialClusterMetrics:
    literature_ids = {mention.mention_id for mention in pocket.residue_mentions}
    cluster_ids = {point.source_mention_id for point in points}
    overlap = literature_ids & cluster_ids
    recall = len(overlap) / len(literature_ids) if literature_ids else 0.0
    precision = len(overlap) / len(cluster_ids) if cluster_ids else 0.0
    union = literature_ids | cluster_ids
    jaccard = len(overlap) / len(union) if union else 0.0
    compactness = _spatial_compactness(points, cluster.centroid)
    is_match = recall >= threshold and precision >= threshold
    reason = "accepted_cluster_pocket_match" if is_match else "below_cluster_match_threshold"
    return SpatialClusterMetrics(
        literature_pocket_id=pocket.pocket_id,
        cluster_id=cluster.cluster_id,
        residue_recall=recall,
        candidate_precision=precision,
        jaccard_similarity=jaccard,
        spatial_compactness=compactness,
        chain_count=len(cluster.chain_ids),
        is_match=is_match,
        reason=reason,
    )


def _spatial_compactness(
    points: list[SpatialMappedResiduePoint],
    centroid: AtomCoordinate | None,
) -> float:
    if centroid is None or not points:
        return 0.0
    return sum(_distance(point.coordinate, centroid) for point in points) / len(points)


def _centroid(coordinates: list[AtomCoordinate]) -> AtomCoordinate:
    return AtomCoordinate(
        x=sum(item.x for item in coordinates) / len(coordinates),
        y=sum(item.y for item in coordinates) / len(coordinates),
        z=sum(item.z for item in coordinates) / len(coordinates),
        atom_name="cluster_centroid",
    )


def _distance(first: AtomCoordinate, second: AtomCoordinate) -> float:
    return math.sqrt(
        ((first.x - second.x) ** 2)
        + ((first.y - second.y) ** 2)
        + ((first.z - second.z) ** 2)
    )


def _unmatched_ids_for_cluster(
    pockets: list[ExtractedLiteraturePocket],
    points: list[SpatialMappedResiduePoint],
) -> set[str]:
    cluster_ids = {point.source_mention_id for point in points}
    literature_ids = set(_all_literature_mention_ids(pockets))
    return literature_ids - cluster_ids


def _all_literature_mention_ids(pockets: list[ExtractedLiteraturePocket]) -> list[str]:
    return sorted(
        {mention.mention_id for pocket in pockets for mention in pocket.residue_mentions}
    )


def _ambiguity_reasons(accepted: list[SpatialClusterAudit]) -> list[str]:
    by_pocket: dict[str, list[str]] = defaultdict(list)
    for audit in accepted:
        for metric in audit.metrics:
            if metric.is_match:
                by_pocket[metric.literature_pocket_id].append(audit.cluster.cluster_id)
    return [
        f"literature pocket {pocket_id} matches multiple equivalent spatial clusters: "
        f"{', '.join(cluster_ids)}"
        for pocket_id, cluster_ids in sorted(by_pocket.items())
        if len(cluster_ids) > 1
    ]


def _candidate_key(candidate: CandidateResidueMapping) -> str:
    residue = candidate.mapped_residue
    return (
        f"{candidate.source_mention.mention_id}:"
        f"{residue.chain_id or ''}:{residue.residue_name}:"
        f"{residue.residue_number}{residue.insertion_code or ''}"
    )


def _residue_key(identity: ResidueIdentity) -> tuple[str, int, str | None, str | None]:
    return (
        identity.chain_id or "",
        identity.residue_number,
        identity.insertion_code,
        identity.residue_name,
    )
