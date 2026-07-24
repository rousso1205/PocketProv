# Stage 13a py3Dmol Viewer Adapter

Stage 13a introduces a Streamlit-facing py3Dmol viewer adapter for existing
report artifacts.

## Scope

The adapter:

- reads existing PDB text and `complete_report.json`;
- renders a protein cartoon;
- renders accepted literature residue contacts where available;
- renders selected Fpocket pocket residues;
- renders parsed Fpocket alpha spheres using their real centers and radii;
- renders final retained grid points;
- reports missing layers as warnings.

The adapter does not:

- run GROBID;
- call an LLM;
- run Fpocket;
- compute new pocket membership;
- rerank candidates;
- change thresholds;
- use ligand coordinates for production interpretation;
- create fixed-radius pocket approximations.

## Streamlit Integration

The frozen benchmark view exposes a `Show 3D viewer` toggle. The viewer is off
by default to avoid unnecessary browser load. When enabled, it displays the
selected frozen Stage 8 result for the chosen target.

Retrospective ligand rendering is intentionally not enabled from
`complete_report.json`. A later validation-only overlay can read Stage 9i
metadata explicitly and label ligand coordinates as post-hoc.

## Layer Semantics

- Protein cartoon: structural context.
- Green sticks/labels: literature-supported residue contacts.
- Cyan sticks/labels: selected Fpocket pocket residue membership.
- Blue translucent spheres: Fpocket alpha spheres.
- Purple small spheres: final grid points.

These colors are visual aids only. They do not modify scientific scores.

## Performance Controls

The adapter supports maximum counts for:

- alpha spheres;
- grid points.

When data is downsampled for browser performance, a warning is preserved.

## Testing

Unit tests cover:

- selected layer counts;
- real alpha-sphere usage;
- grid point rendering from report data;
- downsampling warnings;
- missing selected candidate warnings;
- retrospective ligand layer separation;
- absence of fixed-radius approximation behavior.
