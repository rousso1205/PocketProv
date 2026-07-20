# GSK3B Stage 7 Retrospective Ligand Validation

Stage 7 compares the frozen ranked pocket and frozen Stage 6 grid against the
crystallized ligand in the real 6AE3 structure.

Ligand coordinates were loaded only after pocket ranking and grid generation
were frozen. They did not influence candidate detection, matching, ranking, or
grid construction.

This stage does not run GROBID, Ollama, literature extraction, structure
mapping, Fpocket detection, matching, merging, ranking, grid generation,
docking, visualization, or Streamlit.

## Inputs

- `data/validation/gsk3b/input/6AE3.pdb`
- `data/validation/gsk3b/reports/stage5/ranking.json`
- `data/validation/gsk3b/reports/stage6/selected_ranked_pocket.json`
- `data/validation/gsk3b/reports/stage6/grid_generation_audit.json`
- `data/validation/gsk3b/reports/stage6/docking_box.json`
- `data/validation/gsk3b/reports/stage6/selected_pocket_grid.csv`

## Adapter Policy

The locked structure summary records hetero-compound summaries but not full
hetero atom coordinates. Stage 7 therefore uses a validation-only PDB HETATM
adapter to read ligand heavy atoms directly from the frozen structure file.

The adapter preserves atom name, element, chain ID, residue name, residue
number, insertion code, alternate location, occupancy, and coordinates. It
excludes waters, common ions, crystallization additives, and protein
modifications by target-independent rules.

For GSK3B validation only, the runner selects ligand residue `MRI` after the
candidate inventory is generated. This expected identity does not affect any
Stage 1-6 output.

## Outputs

Written under `data/validation/gsk3b/reports/stage7/`:

- `frozen_input_manifest.json`
- `ligand_candidate_inventory.json`
- `resolved_ligands.json`
- `ligand_atom_metrics.json`
- `ligand_box_overlap.json`
- `ligand_grid_overlap.json`
- `ligand_alpha_sphere_overlap.json`
- `ligand_pocket_contact.json`
- `ligand_copy_metrics.json`
- `ligand_copy_pairings.json`
- `corresponding_copy_validation.json`
- `pooled_metrics.json`
- `stage7_metrics.json`
- `stage7_summary.md`

## Metrics

Stage 7 reports copy-level docking-box coverage, nearest final-grid distances,
coverage at 1.5, 2.0, and 3.0 angstrom thresholds, alpha-sphere
surface-distance coverage, ligand-to-pocket atom distances, and chain/copy
pairings.

Equivalent crystallographic ligand copies are evaluated independently. Pooled
metrics are written as `pooled_across_equivalent_copies_not_used_for_pass` and
are descriptive audit values only. They are not used for scientific pass/fail.

Stage 7 passes only when at least one legitimate corresponding ligand-copy to
selected-pocket-chain pairing satisfies the fixed validation thresholds:

- centroid inside box;
- heavy-atom box coverage at least 0.90;
- grid coverage within 3.0 angstrom at least 0.80;
- alpha-sphere coverage at least 0.75.

Non-corresponding equivalent ligand copies do not reduce another corresponding
copy's validation metrics. All corresponding copies remain reported
independently.

These are retrospective geometric validation metrics only. They are not docking
energies and must not be interpreted as binding affinities.

## Run

```cmd
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage7_ligand_validation.py
```

The command exits non-zero on technical or scientific validation failure.
