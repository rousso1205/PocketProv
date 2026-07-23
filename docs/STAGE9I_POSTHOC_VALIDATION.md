# Stage 9i Post-hoc Validation

Stage 9i adds retrospective ligand and known-pocket validation for frozen
benchmark outputs. It is an evaluation-only milestone.

## Inputs

- `data/benchmark/pilot-real/stage9h_manifest.json`
- Frozen Stage 8 output directories listed in the manifest
- Stage 9h policy benchmark results
- Per-target `validation/posthoc_validation.json`
- Per-target PDB structure files

## Scientific Boundary

Ligand coordinates and known-pocket residues are post-hoc labels only. They are
not production inputs and must not influence:

- literature relevance
- residue extraction
- target attribution
- structure mapping
- Fpocket matching
- candidate ranking
- grid generation
- Stage 9h policy decisions

Ranking scores remain scores, not probabilities.

## Computed Metrics

For each target, Stage 9i reports:

- `ligand_atom_count`
- `ligand_resname_count`
- `ligand_box_coverage`
- `ligand_grid_coverage`
- `alpha_sphere_coverage`
- `known_site_residue_recall`
- `top1_known_pocket_recovery`
- `top3_known_pocket_recovery`

Missing or unavailable data is reported as `null` with a reason. `null` means
unavailable, not zero.

## Ligand Extraction

Ligand atoms are extracted only from PDB `HETATM` records whose residue names
match `known_ligand_resnames` in the target metadata. Residue names listed in
`excluded_hetero_resnames` are ignored.

The parser does not perform chemistry perception, ligand normalization, or
structure repair.

## Coverage Definitions

`ligand_box_coverage` is the fraction of ligand atoms inside the bounding box of
the selected frozen grid points.

`ligand_grid_coverage` is the fraction of ligand atoms within one inferred grid
spacing of at least one selected frozen grid point.

`alpha_sphere_coverage` is the fraction of ligand atoms inside at least one
selected Fpocket alpha sphere.

`known_site_residue_recall` compares post-hoc known residue labels against
residue identities preserved in frozen Stage 8 matching contacts or configured
Stage 8 post-hoc expected residue metrics.

## Outputs

Stage 9i writes:

- `posthoc_validation_summary.json`
- `posthoc_validation_summary.md`
- `targets/<target_id>/posthoc_validation.json`
- `targets/<target_id>/posthoc_validation.md`

These are new benchmark outputs. Frozen Stage 8 files and Stage 9h policy
results are not modified.

## Limitations

- PDB `HETATM` parsing is signature-level retrospective extraction, not chemical
  validation.
- Grid coverage uses the frozen selected grid only.
- Known-pocket recovery is reported only when post-hoc known residues are
  supplied.
- Results are suitable for benchmark interpretation, not production ranking.
