# Stage 13 3D Visualization Plan

Stage 13 will add an interactive 3D visualization layer to the local Streamlit
MVP. This document defines the visual contract only. It does not implement
visualization and does not change code, schemas, tests, or benchmark outputs.

## 1. Visualization Goals

The 3D viewer should help users inspect how literature evidence, Fpocket
geometry, selected residues, and final grid points relate in structural space.

Primary goals:

- make selected pocket geometry inspectable;
- show where accepted literature residues map onto the structure;
- show ambiguous or rejected residue states without implying acceptance;
- display Fpocket alpha spheres as predicted geometry;
- display final grid points as the exportable docking-volume representation;
- optionally display retrospective ligand coordinates only after production
  outputs are frozen;
- preserve the distinction between prediction, literature support, ambiguity,
  and retrospective validation.

The viewer is an audit and review surface. It is not a docking engine and must
not be presented as biological proof.

## 2. Required Visual Layers

### Protein Structure

Display the uploaded or frozen PDB/mmCIF-derived structure as the base layer.

Default representation:

- cartoon or ribbon for protein chains;
- muted chain coloring;
- optional surface representation for context.

The protein layer provides spatial context only.

### Accepted Literature Residues

Display accepted, target-attributed literature residues on the mapped structure.

Default representation:

- sticks or spheres on mapped residues;
- clear labels using residue name, residue number, insertion code, and chain;
- tooltip or side-panel evidence link when available.

These residues are literature-supported evidence, not predicted cavity geometry.

### Rejected and Ambiguous Residues

Rejected residues should not be shown as accepted structure evidence. If shown,
they must be separated visually and semantically from accepted residues.

Default behavior:

- rejected mentions listed in a table, not rendered on the structure unless the
  user explicitly enables a diagnostic overlay;
- ambiguous mappings rendered with a distinct ambiguity color and label;
- no automatic chain selection when multiple mappings remain possible.

### Fpocket Alpha Spheres

Display selected Fpocket alpha spheres as the predicted geometric cavity layer.

Default representation:

- translucent spheres;
- radius taken from parsed Fpocket output;
- never approximate the pocket as one center-plus-fixed-radius sphere.

### Selected Pocket Residues

Display residues belonging to the selected Fpocket candidate or merged pocket.

Default representation:

- light surface or sticks;
- separate color from literature residues;
- labels optional by user control.

Selected pocket residues are predicted geometric membership from Fpocket, not
necessarily literature-supported residues.

### Final Grid Points

Display retained final grid points generated from selected alpha spheres after
convex-hull and clash filtering.

Default representation:

- small points or dots;
- no ligand-derived coloring;
- optional density reduction for performance.

Grid points represent the exportable docking-volume input, not a docking result.

### Optional Retrospective Ligand

Display crystallized or known ligand coordinates only in retrospective
validation mode or when viewing frozen benchmark/post-hoc outputs.

Default representation:

- distinct validation-only color;
- label as retrospective validation;
- hidden by default in production run mode.

Ligand coordinates must never be used to imply production ranking correctness.

## 3. Color and Label Rules

Recommended color semantics:

| Layer | Meaning | Suggested color | Label requirement |
|---|---|---|---|
| Protein | structural context | neutral gray/chain muted | chain optional |
| Accepted literature residue | target-attributed evidence | green | residue, chain, evidence ID |
| Ambiguous residue mapping | unresolved mapping | amber | residue plus ambiguity |
| Rejected residue mention | rejected text evidence | red in table/diagnostic only | rejection reason |
| Fpocket alpha sphere | predicted geometry | blue translucent | sphere ID optional |
| Selected Fpocket residues | predicted pocket membership | cyan or pale blue | residue optional |
| Final grid point | generated grid | purple or magenta dots | grid ID |
| Retrospective ligand | post-hoc validation | orange | ligand resname, validation-only |

Label rules:

- ranking scores must be labelled as scores, not probabilities;
- literature labels must include evidence/provenance references when available;
- ambiguous mappings must not be labelled as resolved;
- ligand labels must include `retrospective only`;
- missing values should show as unavailable, not zero.

## 4. User Controls

Required MVP controls:

- select target/report directory;
- select candidate pocket or selected ranked result;
- toggle protein cartoon;
- toggle selected pocket residues;
- toggle accepted literature residues;
- toggle ambiguous mapping overlay;
- toggle Fpocket alpha spheres;
- toggle final grid points;
- toggle retrospective ligand, disabled or hidden in production mode;
- choose chain visibility;
- reset camera;
- download current report artifacts.

Optional controls:

- alpha-sphere opacity slider;
- grid-point downsampling for large grids;
- residue-label density toggle;
- show/hide rejected residue diagnostics.

## 5. Data Sources

The viewer should read existing artifacts rather than recomputing scientific
state.

Primary sources:

- `complete_report.json` for structure summary, Fpocket candidates, selected
  or merged pockets, grid results, generated files, and source artifacts;
- `pipeline_state.json` for stage state, match audits, ranking explanations,
  selected ranked pocket, and fallback policy;
- `job_manifest.json` for artifact provenance;
- selected PDB/mmCIF input artifact for the base protein structure;
- Fpocket pocket atom and vertex artifacts when available;
- grid export artifacts for final grid points;
- Stage 9i `posthoc_validation_summary.json` only for retrospective overlays.

If an artifact is missing, the UI should show a warning and omit that layer
rather than inventing coordinates.

## 6. What Must Not Be Visualized as Production Evidence

The viewer must not present the following as production evidence:

- crystallized ligands, unless the user is in retrospective validation mode;
- expected benchmark residues;
- post-hoc ligand coverage metrics;
- MMEF benchmark-only policy decisions;
- rejected comparison-protein residues;
- expression tags, space groups, ligand atom labels, citations, or other
  rejected artifacts;
- inferred residues not explicitly supported by article evidence;
- approximated pocket center-radius spheres.

No visual layer may imply that ligand overlap caused the selected production
ranking.

## 7. py3Dmol MVP Approach

The MVP should use `py3Dmol` embedded in Streamlit.

Recommended approach:

1. Load the base PDB text into a `py3Dmol.view`.
2. Apply a neutral cartoon style to the protein.
3. Add accepted literature residues using atom selections by chain and residue
   number.
4. Add selected Fpocket residues with a distinct style.
5. Add alpha spheres as generated sphere shapes using parsed center and radius.
6. Add final grid points as small spheres or points.
7. Add retrospective ligand style only when explicitly enabled.
8. Render the viewer HTML in Streamlit.

The implementation should keep visualization adapters separate from scientific
parsers and calculators.

## 8. Performance Limits

Initial limits:

- warn when structures exceed a practical atom-count threshold;
- downsample grid points by default when the grid is large;
- allow full grid display only on user request;
- cap labels to selected residues unless the user expands them;
- avoid rendering all Fpocket candidates at once;
- render one selected candidate or comparison candidate at a time.

If performance limits are triggered, the UI should preserve the underlying data
and explain that visualization was reduced for browser performance.

## 9. Testing Strategy

Tests should use fixtures only and must not require real GROBID, Ollama, Docker,
Fpocket, or Streamlit browser automation for unit coverage.

Required tests:

- visualization adapter loads PDB text from a relative artifact path;
- accepted literature residue selections preserve chain, residue number, and
  insertion code;
- ambiguous mappings are styled separately from accepted mappings;
- alpha-sphere shapes use parsed Fpocket centers and radii;
- grid points are loaded from existing grid artifacts or report data;
- retrospective ligand layer is disabled by default;
- retrospective ligand layer is labelled validation-only when enabled;
- missing layer data produces warnings rather than fabricated coordinates;
- no fixed-radius pocket approximation is generated;
- no `src/binding_pocket` import is introduced.

Optional validation:

- run Streamlit locally and manually verify layer toggles;
- capture a browser screenshot after the first implementation pass.

## 10. Definition of Stage 13 Implementation Complete

Stage 13 implementation is complete when:

1. the Streamlit app can display a selected protein structure;
2. accepted literature residues are visible and labelled;
3. ambiguous mappings are visually distinct;
4. selected Fpocket alpha spheres render from real parsed Fpocket geometry;
5. selected pocket residues render separately from literature residues;
6. final grid points render from generated grid outputs;
7. retrospective ligand display is optional, off by default, and labelled
   post-hoc only;
8. missing visualization data produces clear warnings;
9. tests cover all visualization adapters;
10. no scientific algorithms, thresholds, rankings, or benchmark outputs are
    changed.

The viewer should make the existing audit trail easier to understand without
changing the scientific decision process.
