# Stage 13b - Retrospective Ligand Overlay

Stage 13b adds an optional validation-only ligand layer to the frozen benchmark
3D viewer. The layer is designed for visual audit of already frozen Stage 8
outputs and Stage 9i post-hoc validation metadata.

## Scope

The overlay is available only in the frozen benchmark viewer. It is off by
default and must be explicitly enabled by the user with the "Show retrospective
ligand (post-hoc only)" toggle.

This milestone does not change:

- production matching;
- ranking;
- Fpocket parsing;
- grid generation;
- policy evaluation;
- benchmark outputs;
- scientific thresholds.

## Data Sources

Ligand atoms are loaded from the target PDB structure HETATM records using each
target's `validation/posthoc_validation.json` metadata.

Only residue names listed in `known_ligand_resnames` are included. Residue names
listed in `excluded_hetero_resnames` are ignored even if they appear among HETATM
records.

## Visualization Contract

The ligand overlay is rendered in a distinct validation-only color and labelled
as retrospective/post-hoc only. It is not used to choose, rank, match, merge, or
alter any pocket.

Existing layers remain independent:

- protein structure;
- selected pocket residues;
- accepted literature residues;
- Fpocket alpha spheres;
- final grid points.

## Missing Data

If post-hoc metadata is unavailable, malformed for the overlay purpose, or
contains no known ligand residue names, the viewer reports a warning and omits
the ligand layer.

If metadata is present but no matching HETATM atoms are found in the structure,
the viewer reports a warning and omits the ligand layer.

Missing ligand values mean unavailable. They are not converted to zero or used
as negative evidence.

## Scientific Guardrails

Ligand coordinates remain retrospective validation only. They must not influence
production matching, ranking, policy eligibility, grid generation, or any future
analysis unless a separate validation-mode design explicitly approves it.

Ranking scores remain scores, not probabilities.

No pocket is approximated as a fixed-radius center sphere. The existing viewer
continues to render Fpocket alpha spheres and exported grid points from frozen
artifacts.

## Completion Definition

Stage 13b is complete when:

- the frozen benchmark viewer exposes an opt-in ligand overlay;
- ligand atoms are loaded only from known post-hoc ligand residue names;
- excluded hetero records are ignored;
- missing metadata or atoms are reported as warnings;
- existing viewer layers still render;
- tests verify the overlay does not mutate ranking or policy fields.
