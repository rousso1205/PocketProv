# Grid Generation

This milestone converts selected Fpocket alpha spheres into a refined 3D grid.
It does not implement docking, ligand-based scoring, P2Rank consensus,
conservation, visualization, or Streamlit orchestration.

## Inputs

The grid layer accepts:

- selected Fpocket or merged-pocket alpha spheres
- selected pocket heavy atoms
- complete protein heavy atoms
- `SelectedPocketReference` describing the selected merged or unmerged source
- configured grid spacing, default `1.5 angstrom`
- convex-hull enablement
- van der Waals clash-filter enablement
- clash tolerance
- maximum grid point count

## Grid Algorithm

The bounding box is built from both selected pocket atoms and selected
alpha-sphere extents. Each alpha sphere contributes:

- `center.x +/- radius`
- `center.y +/- radius`
- `center.z +/- radius`

The regular grid is generated in deterministic `x`, then `y`, then `z` order.
The maximum point count is estimated before point allocation. Invalid spacing is
rejected.

Grid points are retained after alpha-sphere filtering only when they lie inside
at least one selected Fpocket alpha sphere:

`distance(point, sphere_center) <= sphere_radius`

This uses the actual selected alpha spheres. It does not approximate the pocket
with a pocket center and fixed radius.

## Convex-Hull Filtering

When enabled, a convex hull is built from selected pocket heavy atoms. Points
outside the hull are removed and counts are preserved.

If fewer than four pocket atoms are available, or the atoms are coplanar or
otherwise invalid for a 3D hull, the filter returns the input points unchanged
and emits an explicit warning. This is a typed, auditable fallback; hull errors
are not silently skipped.

## Steric Filtering

When enabled, protein heavy atoms are indexed with `scipy.spatial.cKDTree`.
Grid points inside atom-specific van der Waals volumes are removed.

The current radius table includes common elements such as C, N, O, S, P,
halogens, and H, with a documented default radius for unknown elements. The
configured clash tolerance reduces the effective clash radius:

`effective_radius = max(0, van_der_waals_radius - clash_tolerance)`

Counts before and after filtering are preserved.

## Output Metrics

The audit result records:

- raw grid point count
- sphere-filtered count
- hull-filtered count
- final point count
- approximate volume in cubic angstroms
- grid spacing
- bounding box
- warnings
- provenance

Approximate volume is:

`final_point_count * grid_spacing^3`

## Selected-Pocket Source Schema

Grid outputs now use `SelectedPocketReference` for `source_pocket` rather than
requiring a `MergedPocket`.

The older `MergedPocket`-only type was scientifically incorrect because a real
top-ranked result can be an unmerged Fpocket candidate. Representing that
candidate as a one-component merged pocket would invent a merge decision that
did not occur.

`SelectedPocketReference` records only:

- `kind`: `unmerged` or `merged`
- selected result ID
- source component candidate IDs
- chain IDs
- source files and provenance

It does not store atoms or alpha spheres. Geometry still enters grid generation
through explicit resolved geometry inputs: selected alpha spheres, pocket heavy
atoms, and complete protein heavy atoms.

Legacy serialized grid payloads with a `MergedPocket` in `source_pocket` are
migrated to `kind="merged"` when the merged ID, component candidate IDs, chains,
and source-file provenance can be read directly from the payload. No legacy
fields are used to fabricate an unmerged source.

## Exports

The exporter supports:

- XYZ
- PDB-like pseudoatom representation
- CSV

All exports are written through the artifact manager, receive SHA-256 checksums,
and use job-relative `FileArtifact.path` values. Absolute local paths are not
exposed in user-facing artifacts.

## Scientific Boundaries

This grid is derived from selected Fpocket alpha spheres and later filters. It
does not use bound ligands for scoring, does not perform docking, and does not
represent a biological probability.
