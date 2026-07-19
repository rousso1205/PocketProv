# Spatial Clustering And Interface Resolution

This milestone resolves spatial groupings of already sequence-mapped literature
residues. It does not run Fpocket, merge Fpocket pockets, perform ligand
validation, rank pockets, or call Streamlit.

## Responsibility

The spatial clustering layer accepts:

- `MappingResult` residue mappings and all candidate chain mappings
- `StructureParseResult` residue audit coordinates
- refined literature-defined pockets
- configured MeanShift bandwidth, cluster match threshold, minimum cluster size,
  and interface chain count

It returns:

- accepted spatial clusters in `MappingResult.spatial_clusters`
- interface mapping records in `MappingResult.interface_mappings`
- rejected cluster audit records
- overlap metrics for each cluster and literature pocket
- warnings and ambiguity reasons

## Coordinate Source

The primary coordinate is the heavy-atom centroid stored in
`ParsedResidueRecord.centroid_coordinate`. If that value is missing and a C-alpha
coordinate is available, the clusterer uses `ca_coordinate` as a documented
`c_alpha_fallback`. Residues with neither coordinate are excluded from clustering
and produce warnings.

## Clustering

Candidate residue mappings are clustered with scikit-learn `MeanShift` using the
configured bandwidth in angstroms. Every candidate mapping is treated as a
separate spatial point so equivalent chain candidates are not silently collapsed.

Cluster IDs are assigned after deterministic sorting by cluster centroid, so the
same inputs produce stable output ordering.

## Literature Matching Metrics

Every spatial cluster is compared with every literature-defined pocket. For each
pair the audit output records:

- residue recall
- candidate precision
- Jaccard similarity
- spatial compactness
- chain count
- accepted/rejected match reason

The configured cluster match threshold is applied to residue recall and candidate
precision. A cluster below the configured minimum size is rejected even if it
overlaps literature evidence.

## Interface Resolution

Clusters spanning at least the configured number of distinct chains are marked as
interface clusters. Interface mapping records preserve participating chains and
matched clusters.

Equivalent spatial pockets on repeated subunits are preserved. If one literature
pocket matches multiple spatial clusters, the result remains unresolved and
records an ambiguity warning rather than choosing one cluster.

## Scientific Boundaries

This module performs spatial grouping of mapped literature residues only. It does
not infer missing residues, choose among equivalent chains, merge geometric
pocket candidates, use Fpocket geometry, or use bound ligands for production
ranking.
