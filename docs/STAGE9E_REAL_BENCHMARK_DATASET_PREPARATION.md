# Stage 9e Real Benchmark Dataset Preparation

## Purpose

Stage 9e prepares and validates the local dataset required for a future real
three-target pilot benchmark. It is a dataset-readiness milestone only.

Stage 9e does not run Stage 8, Stage 9d, GROBID, Ollama, Docker, Fpocket,
network downloads, or any external service.

## Selected Targets

The preparation manifest defines:

- GSK3B / PDB 6AE3 / kinase
- DHODH / PDB 6OC0 / enzyme
- GPCR target pending user selection

The GPCR record is deliberately named `gpcr-pending` and disabled until the
user selects the receptor, PDB ID, structure file, and legal full-text article.

## Dataset Layout

The local dataset root is:

```text
data/benchmark/pilot-real/
|-- manifest.json
|-- readiness_report.json
|-- readiness_report.md
|-- targets/
|   |-- gsk3b-6ae3/
|   |   |-- structure/
|   |   |-- literature/
|   |   |-- stage8/
|   |   |-- metadata/
|   |   `-- validation/
|   |-- dhodh-6oc0/
|   `-- gpcr-pending/
```

Real `.pdb`, `.cif`, `.mmcif`, and `.pdf` files remain local scientific inputs
and are ignored by Git outside `tests/fixtures/`.

## Manifest Convention

`data/benchmark/pilot-real/manifest.json` is a preparation manifest. It is not
passed directly to Stage 9d because it includes readiness-specific fields such
as `pdb_id`, `dataset_status`, and article metadata paths.

After targets become ready, Stage 9f or Stage 9g should generate a Stage
9d-compatible manifest containing only ready targets and frozen Stage 8 output
paths.

All serialized paths are relative and parent traversal is rejected.

## Legal Full-Text Rules

Stage 9e uses only:

- user-supplied local PDFs;
- user-supplied local PDB/mmCIF files;
- already available legally open local files;
- existing frozen Stage 8 outputs.

Stage 9e does not browse, download, or bypass paywalls.

Because GROBID is not run in this milestone, full-text status is conservative:

- `declared_full_text`: metadata declares the local PDF is full text;
- `unknown`: local PDF exists but full-text status is not declared;
- `missing`: no local PDF is available.

## Current Readiness

Current readiness is `partially_ready`.

GSK3B has local structure and article files available, but the dataset tree
does not currently contain frozen Stage 8 artifacts:

- `stage8_metrics.json`
- `pipeline_state.json`

DHODH requires user-supplied local structure, full-text article, and frozen
Stage 8 outputs.

The GPCR target requires user selection plus local structure, full-text article,
and frozen Stage 8 outputs.

## GSK3B Frozen-Artifact Handling

Stage 9e may copy or register only readiness-required frozen Stage 8 artifacts:

- `stage8_metrics.json`
- `pipeline_state.json`
- optionally `complete_report.json`
- checksum/provenance metadata when available

It must not copy large raw outputs unless a later milestone explicitly needs
them.

## Stage 8 Coupling Review

The current Stage 8 validation wrapper invokes the production pipeline, but its
validation entry point still contains GSK3B-specific constants such as target
name, gene symbol, aliases, UniProt accession, and expected residue labels.

That means Stage 8 is partially generic with target-specific validation-wrapper
constants. Stage 9f should parameterize target identity before running DHODH or
GPCR through the same validation path.

Stage 9e does not modify Stage 8.

## Missing-Input Handling

Missing files are recorded as readiness gaps. A partially ready or blocked
dataset is not treated as a technical failure if every gap is explicit.

No placeholder file may pretend to be a valid structure, article, frozen Stage 8
report, expected residue list, or ligand-validation result.

## Relationship To Stage 9f

Stage 9f should prepare generic real Stage 8 execution for non-GSK3B targets.
Before Stage 9f:

- provide DHODH structure and full-text article;
- select the GPCR target and provide structure/full-text article;
- parameterize Stage 8 target identity;
- decide whether GSK3B frozen Stage 8 reports should be copied from a local
  validation run or regenerated.

## Relationship To Stage 9g

Stage 9g should run Stage 9d over ready frozen outputs only. It should not run
until at least two targets have complete frozen Stage 8 evidence suitable for
Stage 9d export.

## Scientific Safety

- No Stage 8 or Stage 9d run occurs in Stage 9e.
- No external services are called.
- No target-specific Python runner is created.
- No expected residue list is created.
- No ligand data is placed in production manifest fields.
- Retrospective validation placeholders explicitly state that post-hoc data is
  unavailable.
- MMEF is not promoted.

## Known Limitations

- DHODH and GPCR inputs are not yet supplied.
- GPCR target selection is pending.
- GSK3B frozen Stage 8 output is not currently present in the dataset tree.
- Full-text status is metadata-declared, not independently parsed by GROBID in
  this milestone.
