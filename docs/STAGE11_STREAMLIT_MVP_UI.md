# Stage 11 Streamlit MVP UI

Stage 11 replaces the legacy Streamlit prototype with a local UI backed by the
canonical `pocket_platform` package.

## Purpose

The UI makes the current MVP usable from a browser while preserving the
scientific boundaries defined in the project specification:

- Fpocket supplies geometric candidates and alpha spheres;
- literature evidence audits and prioritizes candidates;
- ranking scores are scores, not probabilities;
- ligand and known-pocket labels remain retrospective only;
- human review remains required.

## Modes

### Run Local Analysis

Runs the existing Stage 8 production-compatible wrapper with:

- target name;
- optional gene symbol;
- optional UniProt accession;
- aliases;
- one PDF paper;
- one PDB structure;
- optional post-hoc expected residues.

The current Stage 8 wrapper accepts one PDF and one PDB file. mmCIF and
multi-paper UI support can be added after the run surface is stable.

### Review Frozen Benchmark

Displays frozen Stage 8 summaries for:

- GSK3B / 6AE3;
- DHODH / 6OC0;
- ADRB2 / 3SN6.

It also displays Stage 9h policy comparison summaries.

### Review Post-hoc Validation

Displays Stage 9i retrospective validation metrics. These values are shown as
diagnostic labels only and are not production inputs.

## Implementation Boundary

`app.py` contains Streamlit rendering and calls existing modules. Scientific
logic remains in `src/pocket_platform`.

The UI must not:

- import from the legacy `src/binding_pocket` package;
- perform regex residue extraction;
- approximate pockets with fixed-radius spheres;
- modify ranking thresholds;
- treat retrospective ligand labels as production evidence;
- hide strict validation failures.

## User-Facing Warnings

The UI displays guardrails for:

- score semantics;
- ligand validation separation;
- LLM role limitations;
- Fpocket geometry ownership;
- missing-value semantics;
- human review.

## Known Limitations

- The run form currently exposes the Stage 8 wrapper, not a fully polished
  multi-paper production wizard.
- Service checks and real runs can take several minutes.
- Strict scientific validation may fail even when rankable geometric candidates
  are available.
- The UI does not yet include an interactive 3D structure viewer.
- Benchmark policy comparison remains diagnostic.

## Next UI Improvements

- add service preflight-only mode;
- support multiple PDFs in the UI;
- expose mmCIF once the Stage 8 wrapper accepts it;
- add 3D visualization for selected residues, alpha spheres, and grid points;
- add a report browser with direct download buttons for every artifact;
- add clearer stage-progress streaming for long runs.
