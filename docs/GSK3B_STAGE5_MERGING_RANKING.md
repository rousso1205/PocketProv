# GSK3B Stage 5 Pocket Merging And Ranking

Stage 5 validates fragmented-pocket merging, descriptor normalization, and
explainable baseline ranking from frozen Stage 4 outputs.

This runner does not run GROBID, Ollama, structure parsing, Fpocket execution,
pocket matching, grid generation, ligand validation, visualization, or
Streamlit. It consumes Stage 4 JSON outputs and uses the existing production
modules for merging, descriptor normalization, scoring, and explanations.

## Inputs

- `data/validation/gsk3b/reports/stage4/fpocket_candidates.json`
- `data/validation/gsk3b/reports/stage4/pocket_match_results.json`
- `data/validation/gsk3b/reports/stage4/unique_residue_consolidation.json`

## Adapter Policy

Stage 5 reconstructs the minimal target-independent in-memory adapter objects
required by existing modules from frozen Stage 4 JSON. The adapter may read
locked `FpocketCandidate` objects, locked `PocketMatchResult` objects, Stage 4
candidate metrics, and unique-residue consolidation sidecars.

The adapter must not recalculate Stage 4 contacts, rerun matching, alter parsed
Fpocket candidates, or use benchmark residues before ranking is frozen.
Validation-only fields that are not represented in locked schemas are written
as sidecar JSON and Markdown report fields.

## Outputs

Stage 5 writes:

- `merge_adjacency.json`
- `merge_decisions.json`
- `merged_pockets.json`
- `descriptor_normalization.json`
- `ranking.json`
- `ranking_table.csv`
- `ranking_explanations.json`
- `stage5_metrics.json`
- `stage5_summary.md`

## Scientific Rules

- Merge decisions use configured alpha-sphere adjacency, residue overlap,
  shared literature evidence, same-literature-pocket status, and expansion
  ratio.
- Equal literature recall alone does not justify merging.
- Raw Fpocket descriptors remain unchanged.
- Ranking uses normalized descriptor values only.
- Missing descriptors remain missing and receive no positive fallback.
- Ranking scores are comparative scores, not probabilities.
- Bound ligand coordinates and expected pocket IDs are not used.

## Pass Criteria

Stage 5 passes when at least one rankable result exists, the highest-ranked
result has primary benchmark recall at least `0.75`, all accepted merges satisfy
configured adjacency criteria, rejected merge proposals remain auditable, missing
descriptors receive no positive fallback, ranking is deterministic, and no ligand
or expected candidate ID influences ranking.

## Run

```cmd
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage5_merging_ranking.py
```
