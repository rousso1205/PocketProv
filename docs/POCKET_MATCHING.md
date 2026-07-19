# Pocket Matching

This milestone matches one literature-defined pocket to parsed Fpocket
candidates. It does not merge pockets, calculate final ranking, generate grids,
perform ligand validation, visualize results, or call Streamlit.

## Responsibility

The matcher accepts:

- one refined literature-defined pocket
- resolved or ambiguous candidate residue mappings
- `StructureParseResult` heavy-atom coordinates
- parsed `FpocketCandidate` objects with alpha spheres
- configured contact distance, contact fraction, Jaccard threshold, and maximum
  residue-to-pocket distance

It returns:

- locked `PocketMatchResult` records
- locked `ResiduePocketContact` records
- locked `PocketMatchMetrics`
- accepted and rejected candidate audit records
- per-residue contact audit records
- warnings

## Contact Calculation

For every mapped literature residue and every Fpocket candidate, the matcher
measures distances from each residue heavy atom to every Fpocket alpha sphere.
The distance is measured to the alpha-sphere surface:

`max(0, atom_to_sphere_center_distance - alpha_sphere_radius)`

A heavy atom is contacting when that surface distance is less than or equal to
the configured contact distance. A residue matches a candidate only when:

- its contacting-heavy-atom fraction is at least the configured residue contact
  fraction
- its minimum heavy-atom-to-alpha-sphere distance is within the configured
  contact distance

The matcher does not use pocket-center distance as the primary method and does
not approximate pockets as fixed-radius spheres.

## Candidate Metrics

For every Fpocket candidate, the matcher calculates:

- matched literature residue count
- explicit literature residue denominator
- denominator basis: `successfully_mapped_residues`
- literature recall
- candidate precision
- Jaccard similarity
- mean residue-to-pocket distance
- median residue-to-pocket distance
- maximum residue-to-pocket distance
- evidence completeness
- mapping quality

`ranking_score` remains `None` in this stage. Ranking is a later milestone.

## Ambiguity

Ambiguous chain mappings are evaluated as candidate residue mappings, but recall
counts unique literature mention IDs so equivalent chains cannot inflate the
literature denominator. The audit output preserves every candidate-chain contact.

Interface and blank-chain residues are matched by full residue identity,
including chain ID, residue name, residue number, and insertion code.

## Missing Data

Candidates with no alpha spheres are rejected with warnings. Missing Fpocket
descriptors remain missing on the original `FpocketCandidate`; the matcher does
not invent descriptor values or use descriptors for ranking.

## Scientific Boundaries

This module uses actual alpha spheres and residue heavy atoms. It does not use
bound ligand coordinates, merge Fpocket candidates, rank candidates, build grids,
or validate against crystallized ligands.
