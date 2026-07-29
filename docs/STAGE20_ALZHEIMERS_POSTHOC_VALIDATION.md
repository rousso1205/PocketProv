# Stage 20 Alzheimer’s-8 Post-hoc Validation

Stage 20 adds a retrospective ligand and known-pocket validation layer for the
Alzheimer’s-8 benchmark. It reads frozen Stage 8 outputs, Stage 19 policy
benchmark results, and per-target `validation_reference.json` files.

This milestone does not change Stage 8, Stage 19, matching, ranking, grid
generation, policy thresholds, or production schemas.

## Inputs

- `data/benchmark/alzheimers-8/manifest.json`
- `data/benchmark/alzheimers-8/results/stage19/target_policy_summary.json`
- `data/benchmark/alzheimers-8/targets/<target>/stage8/`
- `data/benchmark/alzheimers-8/targets/<target>/structure/*.pdb`
- `data/benchmark/alzheimers-8/targets/<target>/validation/validation_reference.json`

Each validation reference must declare:

- `validation_mode: post_hoc_only`
- `scientific_use: post_hoc_validation_only`
- `production_exclusion: must_not_influence_matching_ranking_or_grid_generation`

## Reference Preflight

Before computing any retrospective metric, Stage 20 verifies that each configured
ligand copy exists in the target PDB as HETATM records with the exact configured:

- ligand residue name
- chain ID
- residue number
- insertion code, when present

If a configured ligand copy is missing, the target fails preflight. Stage 20 does
not select another ligand, infer another chain, or use a different residue number.

Known residue labels are validated as residue-like strings such as `Lys85` or
`Asp133`. Unsupported reference types are rejected.

## Metrics

For preflight-passing and Stage 8-usable targets, Stage 20 reports:

- ligand atom count
- ligand copy count
- ligand box coverage
- ligand grid coverage
- alpha-sphere coverage
- known-site residue recall when known residues are supplied

For targets whose Stage 8 evidence is not usable, metrics remain `null` with an
explicit reason such as `stage8_evidence_not_usable`. This currently applies to
HDAC2 and CHRM1 until their Stage 8 evidence is repaired and frozen.

`null` means missing or unavailable. It is not numerical zero.

## Outputs

Stage 20 writes:

```text
data/benchmark/alzheimers-8/results/stage20/
  posthoc_validation_summary.json
  posthoc_validation_summary.md
  targets/<target_id>/posthoc_validation.json
  targets/<target_id>/posthoc_validation.md
```

## Command

```powershell
.\.venv\Scripts\python.exe scripts\run_stage20_alzheimers_posthoc_validation.py `
  --benchmark-root data\benchmark\alzheimers-8 `
  --stage19-dir data\benchmark\alzheimers-8\results\stage19 `
  --output-dir data\benchmark\alzheimers-8\results\stage20 `
  --overwrite
```

For CMD, use caret line continuation:

```cmd
.\.venv\Scripts\python.exe scripts\run_stage20_alzheimers_posthoc_validation.py ^
  --benchmark-root data\benchmark\alzheimers-8 ^
  --stage19-dir data\benchmark\alzheimers-8\results\stage19 ^
  --output-dir data\benchmark\alzheimers-8\results\stage20 ^
  --overwrite
```

## Scientific Boundary

Ligand coordinates and known residue labels are retrospective validation labels
only. They are not production evidence.

Stage 20 must not:

- modify frozen Stage 8 outputs
- modify Stage 19 policy outputs
- change matching or ranking
- change grid generation
- change policy thresholds
- promote any policy to production default
- use ligand coordinates to select or rank a pocket

Ranking scores remain scores, not probabilities.
