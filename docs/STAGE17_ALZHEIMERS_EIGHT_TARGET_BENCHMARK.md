# Stage 17 — Alzheimer’s Eight-Target Benchmark Framework

Stage 17 creates an expandable readiness framework for an Alzheimer’s disease
benchmark dataset. It is a benchmark-preparation milestone only.

It does not execute Stage 8 or Stage 9, does not call external services, does
not download structures or literature, and does not generate scientific
benchmark results.

## Purpose

The purpose is to prepare a stronger publication-oriented benchmark scaffold
before adding real target files and frozen outputs. The framework records
whether each target has enough verified local inputs and artifacts to proceed to
later stages.

Readiness is not performance.

## Relationship to Existing Benchmarks

The existing three-target pilot benchmark under `data/benchmark/pilot-real`
remains separate and unchanged.

Stage 17 creates a new readiness-only dataset under:

```text
data/benchmark/alzheimers-8/
```

DHODH and ADRB2 are not part of this Alzheimer’s-8 benchmark unless a later
approved milestone adds them. GSK3B may appear in both benchmark collections,
but the Alzheimer’s-8 GSK3B record starts as readiness metadata only. Frozen
Stage 8 outputs from `pilot-real` must not be imported automatically.

## Targets

The Stage 17 target set is:

- ACHE
- BACE1
- BCHE
- CHRM1
- GSK3B
- HDAC2
- MAOB
- SIGMAR1

## Folder Organization

Each target has the same folder layout:

```text
data/benchmark/alzheimers-8/
    manifest.json
    benchmark_readiness.json
    benchmark_readiness.md
    targets/
        <target_id>/
            metadata/
                target.json
            literature/
            structure/
            stage8/
            validation/
            results/
```

Empty folders are preserved with `.gitkeep` files only. These placeholders are
not scientific evidence.

## Metadata Schema

Each `target.json` contains:

- `target_id`
- `target_name`
- `gene_symbol`
- `protein_class`
- `uniprot_id`
- `preferred_pdb`
- `preferred_chain`
- `preferred_ligand`
- `expected_validation_type`
- `structure_status`
- `literature_status`
- `stage8_status`
- `benchmark_status`
- optional `notes`
- optional `source_provenance`

Scientific identifiers may remain `null` until verified information and real
files are supplied.

`source_provenance` is represented as a list of structured records. Placeholder
records must not fabricate source URLs, DOIs, PDB IDs, UniProt IDs, or article
citations.

## Minimum Metadata for Stage 8

The implemented readiness rule derives the minimal required fields from the
current Stage 8 target configuration needs. A target is minimally complete for
Stage 8 only when these fields have non-placeholder values:

- `target_id`
- `target_name`
- `gene_symbol`
- `protein_class`

Fields such as UniProt ID, preferred ligand, preferred PDB, and validation type
may remain unavailable for Stage 8 readiness unless a later runner contract
requires them.

## Structure and Literature File Rules

Readiness checks are non-processing checks only.

For structures, a valid available file must:

- exist in the target `structure/` directory;
- be non-empty;
- use a supported structure extension from the configuration.

For literature, a valid available file must:

- exist in the target `literature/` directory;
- be non-empty;
- use a supported PDF extension from the configuration.

Stage 17 does not parse PDFs, parse structures, call GROBID, call Gemmi, call
Fpocket, call an LLM, or inspect scientific content.

## Placeholder Detection

A target is placeholder-only if it has placeholder benchmark status, missing key
metadata, missing real structure or literature files, or no frozen Stage 8
artifacts.

Directory existence alone is never evidence of readiness.

## `ready_for_stage8`

`ready_for_stage8` is true only when:

1. minimal metadata is complete;
2. at least one valid structure file is available;
3. at least one valid literature PDF is available;
4. the target is not placeholder-only.

## Frozen Stage 8 Requirements

The current Stage 9 evidence export adapter reads:

- `stage8_metrics.json`
- `pipeline_state.json`

Therefore Stage 17 requires both files before reporting frozen Stage 8 output
availability for Stage 9 readiness.

The Stage 17 readiness framework does not inspect performance values in those
files.

## `ready_for_stage9`

`ready_for_stage9` is true only when:

1. frozen Stage 8 output artifacts are available;
2. required Stage 8 evidence files for export are present;
3. the target is not placeholder-only.

A `stage8/` directory by itself is insufficient.

## `ready_for_publication`

Publication readiness is conservative. It remains false for placeholder-only
targets and also remains false when metadata, inputs, frozen Stage 8 evidence,
retrospective validation metadata, or critical warnings are unresolved.

If full publication-readiness requirements cannot be determined from the
repository, the report states:

```text
Publication readiness cannot be fully determined from repository.
```

## Readiness Reports

The canonical readiness outputs are:

```text
data/benchmark/alzheimers-8/benchmark_readiness.json
data/benchmark/alzheimers-8/benchmark_readiness.md
```

These reports summarize missing structures, missing literature, incomplete
metadata, missing frozen Stage 8 outputs, placeholder-only targets, and targets
ready for later stages.

They do not contain benchmark performance metrics.

## Command

Run readiness assessment from the repository root:

```cmd
.\.venv\Scripts\python.exe scripts\check_stage17_alzheimers_benchmark_readiness.py --benchmark-root data\benchmark\alzheimers-8
```

The command writes the two canonical readiness reports. Missing target files are
reported as readiness failures, not unhandled exceptions. Malformed manifests or
metadata produce a non-zero exit code.

## How to Populate Real Inputs

For each target:

1. Replace placeholder metadata with verified local metadata.
2. Add one or more scientific PDFs under `literature/`.
3. Add one supported structure file under `structure/`.
4. Run Stage 17 readiness.
5. Run Stage 8 only after readiness permits it.
6. Freeze Stage 8 outputs through a later explicit benchmark-freeze milestone.
7. Run Stage 9 evidence export and policy comparison only after Stage 8 outputs
   are frozen.

## Adding Future Targets

Future targets should follow the same structure:

- add a target directory;
- add `metadata/target.json`;
- add empty `literature/`, `structure/`, `stage8/`, `validation/`, and
  `results/` directories;
- update `manifest.json`;
- update tests if the expected target set changes.

## Publication Usage

Stage 17 supports publication planning by separating dataset readiness from
benchmark performance. It documents which targets are prepared, which inputs are
missing, and which targets can proceed to later frozen-output evaluation.

It must not be cited as evidence that any target passed Stage 8, recovered a
ligand, supported MMEF, or improved pocket ranking.

## Safety Statement

Stage 17 does not change production logic, matching, ranking, MMEF, schemas,
thresholds, Stage 8 execution behavior, Stage 9 policy behavior, grid
generation, or post-hoc validation.
