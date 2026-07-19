# Descriptor Normalization

Fpocket parsing preserves raw descriptor values exactly as parsed from Fpocket
output. Ranking uses separate normalized descriptor values produced for one
analysis job candidate set.

This milestone does not modify grid generation, matching, merging,
visualization, P2Rank, conservation, or Streamlit.

## Descriptor Classes

Naturally bounded descriptor:

- `druggability_score`: documented for this platform as a bounded `0..1`
  descriptor. Values outside that range, NaN values, and infinite values are
  rejected.

Unbounded or dataset-dependent descriptors:

- `score`
- `volume`
- `alpha_sphere_count`
- `mean_alpha_sphere_radius`

These descriptors may exceed `1` or depend on target, structure, and candidate
set. They are not normalized with hard-coded global min/max values.

## Per-Job Normalization

Unbounded descriptors use candidate-set min-max normalization:

`normalized_value = (raw_value - candidate_set_minimum) / (candidate_set_maximum - candidate_set_minimum)`

The candidate set is the set of Fpocket candidates for one analysis job. Missing
values are excluded from the min/max calculation and remain missing in the
normalization records.

When all available values for a descriptor are identical, the normalized value
is `0.5`. This neutral deterministic value records that the descriptor is
available but does not differentiate candidates in that job. It must not be
interpreted as evidence that one candidate is better than another.

## Audit Record

Every normalized descriptor record preserves:

- candidate ID
- descriptor name
- raw value
- normalized value
- normalization method
- candidate-set minimum and maximum when applicable
- exclusion reason when unavailable
- provenance

Parsed numerical zero remains a valid raw value and is distinct from missing
data.

## Ranking Boundary

The baseline scorer consumes normalized descriptor values only. It does not
normalize descriptors internally and does not read raw Fpocket descriptor values
as ranking components.

Raw descriptors remain available on `FpocketCandidate.descriptors` for audit.
Ranking scores remain labelled `score_not_probability`; they are deterministic
prioritization scores, not biological probabilities, confidences, or
likelihoods.
