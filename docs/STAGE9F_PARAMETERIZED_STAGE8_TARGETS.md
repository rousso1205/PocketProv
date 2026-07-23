# Stage 9f - Parameterized Stage 8 Target Identity

Stage 9f makes the Stage 8 validation wrapper target-independent without changing the
scientific pipeline, matching thresholds, ranking formula, grid generation, or Stage 1-8
behavior.

## Purpose

Earlier Stage 8 validation was written around the GSK3B benchmark target. That was useful
for proving the end-to-end path, but it made pilot benchmarking awkward because running
DHODH, GPCRs, or future proteins required editing Python source.

The Stage 8 wrapper now accepts a target configuration object that supplies:

- target identifier;
- target protein name;
- optional gene symbol;
- optional UniProt accession;
- target aliases;
- optional canonical or construct sequence;
- optional post-hoc expected residues;
- optional retrospective ligand metadata.

## Scientific Boundary

Expected residues and ligand metadata are retrospective validation inputs only. They must
not affect:

- paper relevance classification;
- residue extraction;
- target attribution;
- refinement;
- sequence mapping;
- Fpocket matching;
- merging;
- ranking;
- grid generation.

Production decisions still come only from the existing pipeline outputs. Post-hoc expected
residues are used only to report benchmark recall after production outputs are frozen.

## Default Compatibility

The existing command remains valid:

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage8_end_to_end.py
```

When no target options are supplied, the wrapper uses the historical GSK3B validation
defaults.

## Generic Target Invocation

A non-GSK3B target can be supplied through command-line fields:

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage8_end_to_end.py `
  --pdf data\benchmark\pilot-real\targets\dhodh-6oc0\literature\article.pdf `
  --structure data\benchmark\pilot-real\targets\dhodh-6oc0\structure\6OC0.pdb `
  --report-directory data\benchmark\pilot-real\targets\dhodh-6oc0\stage8 `
  --target-id dhodh-6oc0 `
  --target-name "Dihydroorotate dehydrogenase" `
  --gene-symbol DHODH `
  --uniprot-id Q02127 `
  --target-alias DHODH `
  --target-alias Q02127
```

Expected residues, when known, can be added as post-hoc validation labels:

```powershell
  --expected-residue Arg136 `
  --expected-residue Tyr356
```

If no expected residues are configured, the Stage 8 wrapper reports post-hoc recall as
`not configured` and does not apply the benchmark recall pass/fail gate.

## JSON Target Configuration

The same target identity can be loaded from JSON:

```json
{
  "target_id": "dhodh-6oc0",
  "target_name": "Dihydroorotate dehydrogenase",
  "gene_symbol": "DHODH",
  "uniprot_id": "Q02127",
  "target_aliases": ["DHODH", "Q02127"],
  "target_sequence_id": "Q02127-canonical",
  "expected_residues": ["Arg136", "Tyr356"]
}
```

Run with:

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage8_end_to_end.py `
  --target-config data\benchmark\pilot-real\targets\dhodh-6oc0\target_config.json `
  --pdf data\benchmark\pilot-real\targets\dhodh-6oc0\literature\article.pdf `
  --structure data\benchmark\pilot-real\targets\dhodh-6oc0\structure\6OC0.pdb `
  --report-directory data\benchmark\pilot-real\targets\dhodh-6oc0\stage8
```

Command-line target fields may override values loaded from the JSON file.

## Current Limitation

The historical script name still mentions GSK3B for backward compatibility. A later
cleanup can add a purely generic script name once Stage 9g starts running multiple real
targets regularly.
