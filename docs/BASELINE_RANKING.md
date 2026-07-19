# Baseline Ranking

This milestone implements explainable baseline pocket ranking. It compares
unmerged Fpocket candidate matches and merged pocket audits using only evidence
already produced by upstream modules.

It does not implement P2Rank consensus, conservation, multi-evidence novelty
fusion, grid generation, ligand validation, visualization, or Streamlit
orchestration.

## Inputs

The scorer accepts bounded component values:

- literature recall
- candidate precision
- Jaccard similarity
- mapping quality
- evidence completeness
- normalized Fpocket score
- normalized druggability score

The component range for this baseline scorer is `0..1`. Values outside that
range, NaN values, and infinite values are rejected rather than silently
normalized. Fpocket descriptors that are missing upstream remain missing here.

Raw Fpocket descriptor values are not ranking inputs. They are normalized
separately per analysis job as described in
`docs/DESCRIPTOR_NORMALIZATION.md`, then passed to the scorer.

## Formula

For each available component:

`normalized_contribution = raw_value * configured_weight / available_weight_sum`

The final `ranking_score` is the sum of normalized contributions.

Unavailable components are excluded from the available-weight denominator. This
renormalizes across available evidence only. Missing values do not receive zero,
positive defaults, or descriptor fallbacks.

If all components are unavailable, or all available components are zero, the
score is exactly `0.0`.

## Missing Data

Every component records:

- raw value
- configured weight
- normalized contribution
- availability
- exclusion reason when unavailable

The scorer emits warnings when components are unavailable. Parsed numerical
zero remains a real available raw descriptor value and is distinct from missing
data. If normalized to `0.0`, it remains an available ranking component rather
than a missing value.

## Score Semantics

The score label is always `score_not_probability`. The ranking score is an
engineering score for deterministic prioritization, not a biological
probability, confidence, or likelihood.

## Explainability

Every ranked pocket includes a deterministic explanation describing:

- strongest positive evidence
- weak available evidence
- missing evidence
- merged or unmerged status
- whether mapping ambiguity remains
- whether Fpocket descriptors are incomplete
- why higher-scoring candidates outrank lower-scoring candidates

Explanations are deterministic and avoid bound-ligand information.

## Ordering

Candidates are ordered by:

1. descending ranking score
2. merged candidates before unmerged candidates when tied
3. pocket ID as the final stable tie-breaker

Merged and unmerged candidates can therefore be compared in one baseline list.

## Scientific Boundaries

The scorer does not normalize raw descriptors internally, call external tools,
inspect protein coordinates, merge pockets, generate grids, or use bound
ligands. Bound ligands remain a separate retrospective validation concept.

The scorer can build input records from existing unmerged match audits and
merged pocket audits when provided with the descriptor-normalization result. For
merged pockets, normalized descriptor components are averaged across available
component descriptors; missing component descriptors remain excluded. This is a
baseline audit choice, not a claim of biological probability.
