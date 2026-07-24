# Stage 14 - Local MVP User Guide

This guide describes the current local MVP for the Pocket Platform. It is a
research-software workflow for auditable, literature-guided binding-pocket
prioritization on a local machine.

The MVP combines:

- GROBID PDF parsing;
- local Ollama structured-output LLM calls;
- deterministic residue filtering and target attribution;
- protein structure parsing and sequence-aware mapping;
- Docker-backed Fpocket execution;
- literature-to-Fpocket matching;
- descriptor normalization and explainable ranking;
- grid generation;
- Streamlit report review and 3D visualization.

The LLM does not directly predict 3D cavities. Fpocket supplies geometric pocket
candidates and alpha spheres. Literature evidence is used to audit, prioritize,
and explain candidate pockets.

## 1. MVP Purpose

The local MVP is intended to answer:

Can a local, open, auditable workflow connect literature residue evidence to real
Fpocket geometry and produce an inspectable pocket/grid candidate?

The MVP is not a fully validated drug-discovery system. Human scientific review
remains required.

## 2. Required Local Services

The local workflow expects:

- Python virtual environment for this repository;
- GROBID service for PDF-to-TEI parsing;
- Ollama service with the configured local model;
- Docker CLI;
- configured Fpocket Docker image;
- Streamlit for the local UI.

No API key is required for the default Ollama-compatible local client.

## 3. Start GROBID

If using the repository Docker Compose service, start GROBID from the repository
root:

```cmd
cd /d "C:\Users\ROUSSO\Documents\binding pocket"
docker compose up -d grobid
```

Then check that the service is reachable at the configured GROBID base URL. The
Streamlit preflight mode also checks GROBID availability.

## 4. Verify Ollama and the Configured Model

Start Ollama using your normal local setup, then verify the configured model is
available:

```cmd
ollama list
```

For long article prompts, the validation runs have used:

```cmd
set POCKET_PLATFORM__LLM__TIMEOUT_SECONDS=900
set POCKET_PLATFORM__LLM__RETRY_COUNT=0
```

The Ollama client uses structured JSON output where configured. Structured
requests use `stream:false`, `think:false`, and a JSON Schema `format`.

## 5. Verify Docker and Fpocket

Check Docker:

```cmd
docker --version
docker ps
```

Check the configured Fpocket image is present or pullable:

```cmd
docker images
```

The Streamlit "Check services only" action performs Docker CLI, Fpocket image,
and Fpocket help checks without creating a scientific job.

## 6. Launch Streamlit

From the repository root:

```cmd
cd /d "C:\Users\ROUSSO\Documents\binding pocket"
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8502
```

Open:

```text
http://localhost:8502
```

## 7. Use Check Services Only

In Streamlit:

1. Select `Run local analysis`.
2. Enter target metadata.
3. Upload one scientific PDF.
4. Upload one PDB structure.
5. Choose a report directory.
6. Click `Check services only`.

This mode checks inputs and local services but does not create a scientific job,
does not call the LLM for analysis, and does not run Fpocket analysis.

The check reports:

- input PDF;
- input structure;
- writable report directory;
- writable job root;
- GROBID;
- Ollama model;
- Docker CLI;
- Fpocket Docker image;
- Fpocket Docker help.

## 8. Run a Local Analysis

In Streamlit:

1. Select `Run local analysis`.
2. Provide target name, optional gene symbol, optional UniProt accession, and
   aliases.
3. Upload the article PDF and PDB structure.
4. Optionally provide post-hoc expected residues. These are retrospective only
   and do not influence ranking.
5. Click `Run analysis`.

The run uses the existing Stage 8 production-compatible wrapper. Outputs include
preflight diagnostics, pipeline state, job manifest, complete JSON/Markdown
reports, matching/ranking evidence, and grid artifacts when grid generation
succeeds.

## 9. Review Frozen Benchmark Outputs

Select `Review frozen benchmark` in Streamlit to inspect the frozen three-target
benchmark:

- GSK3B / 6AE3;
- DHODH / 6OC0;
- ADRB2 / 3SN6.

The view shows Stage 8 status and Stage 9h policy comparison summaries. Frozen
outputs are reference artifacts and should not be modified during review.

## 10. Use the 3D Viewer Layers

In the frozen benchmark view, open a target and enable `Show 3D viewer`.

Available layers:

- protein structure: light gray context;
- accepted literature residues: green evidence residues;
- selected pocket residues: cyan Fpocket candidate residues;
- Fpocket alpha spheres: blue predicted geometry;
- final grid points: purple exported grid;
- retrospective ligand: orange post-hoc validation overlay.

Each layer can be toggled independently. Hiding a layer changes only the display,
not the underlying report, ranking, matching, or grid.

## 11. Strict Validation Failure Versus Rankable Geometric Matches

Stage 8 separates technical success from scientific validation.

`Technical success: yes` means the pipeline completed and produced outputs.

`Scientific validation passed: no` can still occur when strict acceptance checks
fail. For example, a pocket may have strong literature-residue recall and real
geometric contact, but fail the strict Jaccard threshold because the literature
mentions only a sparse subset of a larger Fpocket cavity.

Rankable geometric matches are candidates with usable contact evidence that can
be compared and audited. They are not automatically strict literature matches.

## 12. Retrospective Ligand Overlays

The ligand overlay is optional and off by default. It uses each target's
`validation/posthoc_validation.json` metadata and PDB HETATM records.

Only `known_ligand_resnames` are shown. `excluded_hetero_resnames` are ignored.

Ligand coordinates are retrospective validation only. They must not influence
production matching, ranking, grid generation, selected-pocket choice, or policy
decisions.

## 13. Ranking Scores

Ranking scores are scores, not probabilities, confidences, or likelihoods.

They combine available normalized evidence components, such as literature recall,
candidate precision, Jaccard similarity, mapping quality, evidence completeness,
normalized Fpocket score, and normalized druggability score.

Missing evidence remains missing. Available weighted components are normalized
for scoring according to the configured ranking contract.

## 14. Missing Values

`null`, `None`, or unavailable display values mean the value was missing or could
not be computed from available evidence.

Missing values do not mean zero unless a metric is scientifically defined as
zero by its own contract.

The MVP must not invent scientific descriptor values, confidence values, residue
mappings, or ligand coverage values.

## 15. Known Local MVP Limitations

Current limitations include:

- strict Stage 8 scientific validation may fail despite rankable geometric
  candidates;
- three-target benchmark evidence is too small to promote MMEF as the production
  default;
- Streamlit is a local MVP interface, not a deployed multi-user system;
- retrospective ligand overlays are available only in frozen benchmark review;
- the UI currently accepts PDB uploads for local analysis;
- human review is required for scientific interpretation;
- no docking, P2Rank consensus, conservation analysis, or publication-grade
  benchmark expansion is included in the MVP.

## 16. Troubleshooting

If preflight fails:

- check that the PDF and PDB files exist and are valid inputs;
- check that the report directory and configured job root are writable;
- confirm GROBID is running;
- confirm Ollama is running and the configured model is installed;
- confirm Docker Desktop or Docker Engine is running;
- confirm the Fpocket Docker image is available.

If Streamlit reports missing frozen artifacts, confirm the frozen benchmark
directories exist under `data/benchmark/pilot-real/targets/.../frozen/stage8`.

If a local analysis completes technically but fails strict scientific validation,
review:

- `stage8_summary.md`;
- `stage8_metrics.json`;
- `complete_report.json`;
- matching audit records;
- ranking explanations;
- grid artifacts.

## 17. v0.1 Local MVP Release Checklist

Before marking the local MVP complete:

- repository tests pass;
- Ruff passes;
- mypy passes for `src/pocket_platform`;
- Streamlit launches locally;
- preflight-only mode works without creating a scientific job;
- frozen benchmark review loads all three targets;
- 3D viewer layers render independently;
- retrospective ligand overlay remains default off;
- ranking scores are labelled as scores, not probabilities;
- ligand and known-pocket data remain post-hoc only;
- generated runtime outputs are not accidentally committed;
- README and user-facing documentation describe the MVP as research software
  under development.
