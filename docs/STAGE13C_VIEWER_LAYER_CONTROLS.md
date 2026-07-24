# Stage 13c - Viewer Layer Controls

Stage 13c polishes the local Streamlit MVP viewer without changing any
scientific pipeline behavior.

## Scope

This milestone adds UI controls for already available visualization layers and
groups report artifacts for easier review. It does not change matching, ranking,
Fpocket parsing, grid generation, policy evaluation, schemas, thresholds, or
benchmark outputs.

## Viewer Layers

The frozen benchmark viewer exposes independent toggles for:

- protein structure;
- accepted literature residues;
- selected pocket residues;
- Fpocket alpha spheres;
- final grid points;
- retrospective ligand overlay.

The retrospective ligand layer remains off by default and is labelled as
post-hoc validation only.

## Legend

The viewer displays a compact layer legend:

- light gray: protein context;
- green: literature-supported evidence;
- cyan: selected Fpocket pocket residues;
- blue: Fpocket alpha spheres;
- purple: exported grid points;
- orange: retrospective ligand validation only.

## Artifact Browser

Report artifacts are grouped by file type:

- JSON reports;
- Markdown reports;
- CSV tables;
- PDB structure/grid files;
- XYZ grid files.

The browser displays paths relative to the selected report directory. It does
not expose absolute local paths.

## Scientific Guardrails

Layer controls hide or show visual elements only. They do not modify the loaded
reports, ranking scores, policy decisions, selected pockets, grid coordinates,
or post-hoc validation results.

Ligand coordinates remain retrospective only and must not influence production
matching, ranking, or grid generation.

Ranking scores remain scores, not probabilities.

## Completion Definition

Stage 13c is complete when:

- each viewer layer can be toggled independently;
- the retrospective ligand toggle remains default off;
- layer colors and meanings are visible in the UI;
- report artifacts are grouped by type;
- tests verify grouped artifacts and hidden-layer behavior.
