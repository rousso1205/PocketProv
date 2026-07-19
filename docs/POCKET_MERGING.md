# Pocket Merging

This milestone evaluates whether fragmented Fpocket candidates should be merged.
It does not implement final ranking, P2Rank consensus, evidence fusion, grid
generation, ligand validation, visualization, or Streamlit orchestration.

## Responsibility

The merge layer accepts parsed `FpocketCandidate` objects plus
literature-to-pocket matching audit records. It builds a candidate adjacency
graph and merges only connected components whose pairwise relationships satisfy
configured geometry and evidence rules.

The layer uses actual Fpocket alpha spheres and candidate residue sets. It does
not use pocket-center distance as the only criterion and does not approximate
pockets as fixed-radius spheres.

## Pairwise Adjacency

For every candidate pair, the audit output records:

- candidate IDs
- minimum alpha-sphere surface-to-surface distance
- alpha-sphere connectivity
- candidate residue overlap
- shared mapped-literature residue evidence
- whether both candidates match the same literature-defined pocket
- merged expansion ratio
- criteria passed
- criteria failed
- merge decision
- rejection reason

The alpha-sphere distance is measured as:

`max(0, center_distance - radius_a - radius_b)`

The residue-overlap value is an overlap coefficient over full residue identity:
chain ID, residue name, residue number, and insertion code.

## Merge Rules

A pair can merge only when:

- both candidates have usable alpha-sphere geometry
- the minimum alpha-sphere separation is within the configured threshold
- the merged expansion ratio is within the configured maximum
- the evidence is meaningful through the same literature pocket, shared mapped
  literature residues, or configured residue overlap
- the `require_same_literature_pocket` setting is satisfied

Rejected proposals are preserved for audit. Adjacent but unrelated pockets,
different literature pockets, excessive expansion, missing geometry, and absent
meaningful evidence all remain explicit rejection states.

## Connected Components

Eligible pairwise edges form an undirected adjacency graph. Connected components
with more than one candidate become merged-pocket proposals. Output ordering is
deterministic by candidate ID.

## Merged Metrics

Merged candidate metrics are recalculated from the component matching audits and
the union candidate residue set. They are not produced by summing component
scores.

The merged audit preserves:

- component candidate IDs
- union alpha spheres
- union residues
- union source artifacts
- component match results
- merged literature recall
- merged candidate precision
- merged Jaccard similarity
- spatial compactness
- warnings

`ranking_score` remains `None`. Ranking is a later milestone, and ranking scores
are not probabilities.

## Scientific Boundaries

This module never uses bound ligand coordinates in production mode. Ligand-based
bridge checks remain a future retrospective-validation capability and are not
part of this milestone.
