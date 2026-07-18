# Pocket Platform

Pocket Platform is research software under development for auditable,
literature-guided protein binding-pocket prioritization.

The project is inspired by the workflow described in "Leveraging large language
models for literature-driven prioritization of protein binding pockets." The
software does not use an LLM to directly predict 3D cavities. Geometric pocket
candidates come from Fpocket; literature-derived residue evidence is used to
filter, prioritize, and audit those candidates.

## Baseline Workflow

The intended local workflow is:

1. Accept a target protein name, optional identifiers, a PDB or mmCIF structure,
   and one or more scientific PDFs.
2. Convert PDFs to structured text with GROBID.
3. Assess paper relevance for residue-level small-molecule binding-site evidence.
4. Extract and refine literature-supported residue mentions.
5. Reject artifacts, comparison-protein residues, ligand atom labels,
   expression tags, crystallographic notation, and unrelated sites.
6. Map literature residues onto compatible structure chains by sequence
   correspondence.
7. Preserve equivalent chains and resolve interface pockets through spatial
   clustering.
8. Run Fpocket and parse real pocket atoms, alpha spheres, scores,
   druggability, and volume.
9. Match literature-defined pockets to Fpocket candidates.
10. Merge fragmented candidates only when justified by geometry, literature
    evidence, or retrospective ligand validation mode.
11. Convert selected alpha spheres to a 1.5 angstrom grid and apply geometric
    refinement.
12. Export an auditable report, tables, structures, grids, and visualization.

## Current Architecture

The active package is `pocket_platform` under `src/`. The current architecture
is organized around:

- Pydantic schemas for auditable scientific contracts.
- Target-independent configuration and scientific thresholds.
- Job and input management with per-job artifact manifests.
- GROBID-based PDF-to-TEI parsing and conservative article cleaning.
- Protocol interfaces for LLM, PDF parsing, and geometric pocket detection.

The legacy `binding_pocket` prototype is retained temporarily for migration
reference only. New `pocket_platform` code must not import it.

## Completed Milestones

- Project specification and architecture documentation.
- Locked Pydantic schema contracts.
- Configuration and threshold management.
- Job/input validation and artifact manifest handling.
- GROBID client, TEI parser, and article cleaner.

## Planned Pipeline

Still planned:

- Article relevance classification.
- Residue and literature-pocket extraction.
- Clause-level target attribution and refinement.
- Protein structure parsing with PDB/mmCIF support.
- Sequence and chain mapping.
- Spatial clustering and interface-pocket resolution.
- Fpocket execution and full output parsing.
- Literature-to-geometry matching and pocket merging.
- Grid construction and refinement.
- Ranking, reporting, visualization, and exports.

## Local Development

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the project in editable mode with development tools:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Copy `.env.example` to `.env` only for local overrides. Do not commit secrets.

## Quality Checks

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy src/pocket_platform
```

## GROBID

Start the local GROBID service with Docker:

```powershell
docker compose up grobid
```

The default service URL is `http://localhost:8070`.

## Scientific Limitations

This repository does not yet implement the full platform. Current code should
not be treated as a finished binding-pocket predictor.

Ranking scores are ranking scores, not biological probabilities. Missing
scientific values must remain missing rather than receiving positive defaults.
Bound ligand coordinates are for retrospective validation only unless the user
explicitly chooses validation mode; they are not production ranking inputs.

## Auditability Principles

Every generated file should have provenance. Every accepted literature residue
must retain supporting evidence. Every rejected mention must retain a rejection
reason. Chain ambiguity must remain visible until a later module resolves it
explicitly.
