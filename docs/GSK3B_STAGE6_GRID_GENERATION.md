# GSK3B Stage 6 Grid Generation

Stage 6 generates a ligand-independent 3D grid for the frozen top-ranked Stage
5 result. It consumes Stage 4/5 validation outputs and uses existing grid,
convex-hull, and steric-filter modules.

This stage does not run GROBID, Ollama, literature extraction, sequence mapping,
Fpocket detection, pocket matching, pocket merging, ranking, ligand validation,
docking, visualization, or Streamlit.

## Inputs

- `data/validation/gsk3b/input/6AE3.pdb`
- `data/validation/gsk3b/reports/stage4/fpocket_candidates.json`
- `data/validation/gsk3b/reports/stage5/ranking.json`
- `data/validation/gsk3b/reports/stage5/ranking_table.csv`
- `data/validation/gsk3b/reports/stage5/merged_pockets.json`

## Adapter Policy

Stage 6 consumes the frozen ranking result. It does not rerank candidates or
manually select a pocket ID.

The current locked grid schema stores `GridGenerationResult.source_pocket` as a
`MergedPocket`, while real Stage 5 may select an unmerged candidate. To avoid
schema churn, Stage 6 records selected unmerged or merged source metadata in
sidecar outputs and uses lower-level production grid functions directly. No
fake merged pocket is created for unmerged results.

Stage 4 candidate JSON preserves residues and alpha spheres, but not the parsed
pocket atom coordinate audit. Stage 6 therefore resolves selected Fpocket
residue identities back to the parsed structure atom records to obtain pocket
heavy atoms. This is target-independent and does not alter Fpocket geometry.

## Outputs

Written under `data/validation/gsk3b/reports/stage6/`:

- `selected_ranked_pocket.json`
- `grid_generation_audit.json`
- `docking_box.json`
- `selected_pocket_grid.xyz`
- `selected_pocket_grid.csv`
- `selected_pocket_grid.pdb`
- `vina.conf`
- `gnina_box.txt`
- `stage6_metrics.json`
- `stage6_summary.md`

## Scientific Rules

- Grid generation uses selected Fpocket alpha spheres and selected pocket heavy
  atoms.
- Convex-hull fallback warnings remain auditable.
- Steric filtering uses protein heavy atoms from parsed protein residues only.
- Ligand coordinates, morin coordinates, expected pocket IDs, and expected box
  dimensions are not used.
- Docking-box values are derived only from the final retained grid.
- Ranking scores remain labelled `score_not_probability`.

## Run

```cmd
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage6_grid_generation.py
```

The command exits non-zero if technical or scientific validation fails.
