# AGENTS.md

## Primary Contract

`docs/PROJECT_SPECIFICATION.md` is the primary project contract for this repository. Agents must read and follow it before making scientific, architectural, or implementation changes.

## Project Purpose

Build an open-source, auditable, literature-guided protein binding-pocket prioritization platform.

The platform combines literature-derived residue evidence with real Fpocket geometric candidates. The LLM does not directly predict 3D cavities. Fpocket provides geometric pocket candidates and alpha spheres; literature residues filter, prioritize, and audit those candidates.

## Technical Baseline

- Python 3.11
- `src`-based package layout
- Streamlit for the initial interface
- FastAPI-ready service modules
- Pydantic for data validation
- GROBID for PDF parsing
- Fpocket for geometric pocket detection
- Biopython and Gemmi for protein structures
- NumPy and SciPy for geometry
- scikit-learn MeanShift for spatial clustering
- py3Dmol for MVP visualization
- pytest, ruff, and mypy
- Docker Compose for external services

## Coding Rules

- Use `pathlib` for paths.
- Use type hints on public functions.
- Add scientific docstrings.
- Keep UI code separate from scientific logic.
- Keep external-command wrappers separate from parsers.
- Never use `shell=True`.
- Never ignore failed external commands.
- Never use broad exception handlers without re-raising meaningful errors.
- Use Pydantic models at module boundaries.
- Keep thresholds configurable.
- Avoid hidden global state.
- Add deterministic tests for each scientific calculation.
- Do not add dependencies without explaining the need.

## Scientific Rules

- Preserve source evidence for every accepted residue.
- Preserve rejection reasons.
- Perform clause-level target attribution.
- Do not accept comparison-protein residues.
- Do not treat His-tags, space groups, ligand atom positions, or citations as protein residues.
- Do not infer residues from general protein knowledge.
- Do not silently resolve chain ambiguity.
- Map all compatible chains before spatial clustering.
- Use actual Fpocket output files and alpha spheres.
- Do not model pockets as center-plus-fixed-radius approximations.
- Do not use bound ligands for production ranking.
- Missing scientific values must be `null`, not invented.
- Label ranking scores as scores, not probabilities.
- Keep intermediate outputs auditable.
- Human review must remain possible.
- New `pocket_platform` code must not import from or depend on the legacy `src/binding_pocket` prototype.

## Working Style

- Inspect existing code before modifying it.
- For complex work, provide a plan before implementation.
- Implement one module per task.
- Keep diffs small and reviewable.
- Do not refactor unrelated modules.
- Run relevant tests after every implementation.
- Report exact commands and results.
- Stop and ask before making a major architecture change.
- Do not mark a task complete if tests fail.

## Required Checks

Run these checks before marking implementation work complete:

```powershell
pytest
ruff check .
mypy src
```

If a check cannot be run, report why and do not claim full validation.

## Nested AGENTS.md Files

Nested `AGENTS.md` files may be added later for module-specific instructions. For example:

- `src/binding_pocket/literature/AGENTS.md` for extraction, target attribution, and GROBID rules.
- `src/binding_pocket/fpocket/AGENTS.md` for external-command wrappers and Fpocket parser rules.
- `src/binding_pocket/structure/AGENTS.md` for PDB/mmCIF parsing, sequence mapping, and chain ambiguity rules.
- `src/binding_pocket/grid/AGENTS.md` for alpha-sphere grid conversion, convex-hull filtering, and clash filtering.

When nested files exist, the most specific `AGENTS.md` applies to files within its directory. If instructions conflict, follow the more specific nested instructions unless they violate `docs/PROJECT_SPECIFICATION.md` or higher-level safety requirements.

## Non-Implementation Reminder

Do not implement application code unless the current task explicitly asks for it.
