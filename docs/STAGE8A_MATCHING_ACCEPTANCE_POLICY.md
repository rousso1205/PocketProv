# Stage 8a Matching Acceptance Policy

## 1. Executive Summary

Stage 8a defines a target-independent scientific policy for interpreting
literature-to-Fpocket matching results. It is a read-only policy specification:
it does not change production behavior, matching thresholds, schemas, tests,
ranking math, grid generation, or Stage 8 pass/fail semantics.

The central policy is to separate these concepts:

- geometric eligibility
- strict literature-overlap acceptance
- ranking
- high-confidence interpretation
- retrospective ligand validation

Jaccard similarity remains scientifically useful, but this policy does not
assume it should be a universal hard gate before ranking. Sparse literature
residue sets can recover the correct geometric pocket while producing low
Jaccard against a larger Fpocket residue set.

## 2. Problem Statement

The current production matcher evaluates every Fpocket candidate against mapped
literature residues using heavy-atom-to-alpha-sphere contacts. It computes
literature recall, candidate precision, Jaccard similarity, and residue-to-pocket
distances. Candidates can be rejected when Jaccard is below the configured
threshold.

In the GSK3B Stage 8 validation run, the pipeline completed technically and
generated a selected pocket grid, but strict scientific validation did not pass:

- `technical_success: yes`
- `fpocket_candidate_count: 83`
- `strict_acceptance_passed: no`
- `rankable_geometric_match_count: 21`
- `geometric_validation_success: yes`
- `failed_checks: matching_pocket_missing`

The best geometric candidate was `pocket81`:

- unique literature-residue recall: `1.000`
- candidate precision: `0.320`
- Jaccard similarity: `0.151`
- strict acceptance failure: `jaccard_below_threshold`

This is not automatically evidence of a wrong pocket. It may indicate that the
literature residue set is sparse relative to the full geometric cavity.

## 3. Why Sparse Literature Sets Create Low Jaccard

Literature papers often report only a subset of binding-site residues:

- a few hinge or catalytic residues in a kinase ATP site
- catalytic residues in a protease pocket
- selected orthosteric contacts in a GPCR
- mutagenesis-sensitive residues in an allosteric site
- residues visible in a figure caption or interaction diagram

Fpocket, by contrast, returns a geometric pocket candidate that can include the
larger cavity residue set. If the literature set is small and the Fpocket set is
large, then:

- recall can be high because the candidate contains all literature residues
- precision can be moderate because the candidate includes additional cavity
  residues
- Jaccard can be low because the union is large

This pattern should be audited rather than collapsed into a single pass/fail
label.

## 4. Formal Terminology

### contact_bearing_candidate

An Fpocket candidate with at least one valid mapped literature-residue geometric
contact to the pocket representation. Contacts must use mapped residue heavy
atoms and real Fpocket alpha spheres, not pocket-center approximations.

### rankable_geometric_candidate

A contact-bearing candidate that satisfies the minimum eligibility policy to
proceed to merging and ranking. Eligibility is distinct from strict acceptance.
Exact thresholds are not finalized by this document.

### strictly_accepted_match

A rankable candidate that also passes configured strict overlap and distance
criteria, such as Jaccard, precision, and residue-to-pocket distance limits.

### selected_ranked_candidate

The highest-ranked eligible result after matching, optional merging, descriptor
normalization, and explainable baseline ranking.

### high_confidence_literature_match

A selected candidate meeting a stronger evidence profile: high unique-residue
recall, reasonable precision and Jaccard, complete provenance, reliable mapping,
and no severe ambiguity. This is an interpretation label, not a probability.

### post_hoc_ligand_validated_candidate

A selected candidate evaluated retrospectively against known ligand coordinates
after production outputs are frozen. Ligand validation must not influence
production ranking.

### strict_science_non_pass

A result where the pipeline produced technically valid and geometrically
rankable candidates, but no candidate passed the current strict acceptance
policy. These candidates must not be relabelled as strictly accepted.

## 5. State-Transition Policy

```text
Fpocket candidate
    |
    v
Valid mapped literature-residue contact?
    |
    v
contact_bearing_candidate
    |
    v
Eligibility criteria passed?
    |
    v
rankable_geometric_candidate
    |
    v
Strict overlap criteria passed?
    |-- yes --> strictly_accepted_match
    |-- no  --> rankable strict_science_non_pass
    |
    v
Merging and ranking
    |
    v
selected_ranked_candidate
    |
    v
Optional retrospective ligand validation
```

Downstream stages may not invent information missing from upstream stages.
Rejected candidates remain rejected in their audit records even if they are
eligible for diagnostic ranking.

## 6. Eligibility Criteria

Future eligibility should consider:

- at least one valid mapped literature-residue contact
- configurable minimum unique literature-residue recall
- complete mapping and evidence provenance
- valid candidate geometry, including alpha spheres
- no unresolved fatal target attribution ambiguity
- no unresolved fatal chain ambiguity
- deterministic audit trail

The exact numeric thresholds are undecided. They require multi-protein
benchmarking and must not be selected from GSK3B alone.

## 7. Strict Acceptance Criteria

Strict acceptance may require:

- rankable eligibility already passed
- Jaccard similarity above a configured threshold
- candidate precision above a configured threshold
- contact-distance metrics within configured limits
- sufficient evidence completeness
- no severe chain or attribution ambiguity

Jaccard remains scientifically valuable. It should be reported, preserved in
audits, used for comparison, and may contribute to ranking. This document does
not approve treating Jaccard as a universal pre-ranking gate for all targets.

## 8. Ranking Semantics

Ranking should compare eligible geometric candidates using available evidence:

- literature recall
- candidate precision
- Jaccard similarity
- mapping quality
- evidence completeness
- normalized Fpocket score
- normalized druggability score

Missing scientific values remain missing and receive no positive fallback.
Ranking scores are deterministic scores, not biological probabilities,
confidences, or likelihoods.

Rejected strict-overlap candidates may be rankable only when they preserve a
clear rejection reason such as `jaccard_below_threshold`. Zero-contact
candidates, candidates with no usable geometry, and zero-denominator candidates
must remain non-rankable.

## 9. High-Confidence Interpretation

A high-confidence literature match may combine:

- strong unique-residue recall
- reasonable candidate precision and Jaccard
- strong explainable ranking score
- complete literature evidence provenance
- reliable sequence and chain mapping
- no severe ambiguity
- optional retrospective ligand support

This label must remain distinct from `strictly_accepted_match` unless all strict
criteria are satisfied. It must not be described as a probability.

## 10. Retrospective Ligand Validation Boundary

Bound ligand coordinates are retrospective validation inputs only. They must not
be used for production ranking, production matching, pocket merging, or grid
selection unless the user explicitly enters a validation mode.

Ligand validation may report:

- ligand overlap with selected geometry
- ligand centroid position relative to the docking box
- ligand coverage by the final grid
- ligand distance to selected alpha spheres

Failure or success of retrospective ligand validation must not alter the
production selected candidate.

## 11. Failure Semantics

### No contact-bearing candidates

Fail closed. Technical execution may succeed, but geometric validation fails.
No ranking and no grid should be produced from non-contact geometry.

### Contact-bearing candidates exist, but none are eligible

Preserve all audits. Report geometric eligibility failure. Do not rank or
generate a selected-pocket grid.

### Rankable candidates exist, but no strict match exists

Ranking and grid generation may proceed. Report `strict_science_non_pass`.
Do not call any candidate strictly accepted.

### Strict matches exist

Continue ranking. The selected result may be labelled as strict accepted if the
selected candidate itself satisfies strict criteria.

### Retrospective ligand validation fails

Do not alter production selection. Report the ligand-validation outcome
separately.

## 12. Required Audit and Report Fields

Proposed production output fields:

- `total_fpocket_candidate_count`
- `contact_bearing_candidate_count`
- `rankable_geometric_candidate_count`
- `strictly_accepted_match_count`
- `rejected_match_audit_count`
- `selected_ranked_candidate_id`
- `selected_ranked_candidate_kind`
- `selected_candidate_unique_recall`
- `selected_candidate_precision`
- `selected_candidate_jaccard`
- `selected_candidate_contact_count`
- `selected_candidate_ambiguity_status`

Proposed scientific interpretation fields:

- `geometric_validation_success`
- `strict_acceptance_passed`
- `strict_science_non_pass_reason`
- `high_confidence_literature_match`

Proposed validation-only fields:

- `post_hoc_ligand_validation_status`
- ligand-overlap metrics
- docking-box ligand coverage
- benchmark expected-residue recall

Current Stage 8 reporting partially implements this separation with
`matching_pocket_count`, `strict_acceptance_passed`,
`rankable_geometric_match_count`, and `geometric_validation_success`. These are
current operational reporting fields, not final approved scientific policy.

## 13. GSK3B Worked Examples

### A. pocket81

- recall: `1.000`
- precision: `0.320`
- Jaccard: `0.151`
- proposed status:
  - contact-bearing: yes
  - rankable: potentially yes
  - strict accepted: no under the current `0.50` Jaccard threshold
  - interpretation: rankable strict-science non-pass

### B. pocket1

- recall: `1.000`
- precision: `0.281`
- Jaccard: `0.153`
- proposed status:
  - contact-bearing: yes
  - rankable: potentially yes
  - strict accepted: no
  - interpretation: rankable strict-science non-pass

### C. pocket2

- recall: `1.000`
- precision: `0.237`
- Jaccard: `0.138`
- proposed status:
  - contact-bearing: yes
  - rankable: potentially yes
  - strict accepted: no
  - interpretation: rankable strict-science non-pass

### D. zero-contact candidate

- contact-bearing: no
- rankable: no
- strict accepted: no
- interpretation: fail closed for candidate admission

## 14. Multi-Protein Benchmark Plan

Thresholds should be selected only after benchmarking diverse targets:

- kinase ATP-site protein
- protease
- GPCR
- allosteric pocket
- multimeric or interface pocket
- shallow surface pocket

For each protein collect:

- literature residue-set size
- Fpocket candidate residue-set size
- unique recall
- precision
- Jaccard
- minimum and median contact distance
- rank position
- crystallographic ligand overlap
- docking-box ligand coverage
- chain ambiguity
- literature evidence completeness

Evaluate:

- Jaccard as hard gate
- Jaccard as ranking feature
- recall-first eligibility
- multi-metric eligibility
- target-class-specific calibration
- global versus per-class thresholds

No final numeric thresholds should be recommended from GSK3B alone.

## 15. Scientific Safety Constraints

- No protein-specific exceptions.
- No blind threshold lowering.
- No benchmark residue use in production matching.
- No ligand-coordinate use in production ranking.
- No relabelling of rejected candidates as accepted.
- Preserve all rejected audits.
- Ranking scores are scores, not probabilities.
- Strict acceptance and geometric eligibility must remain distinct.
- Missing scientific values remain missing.
- Chain ambiguity must not be silently resolved.
- Literature residues must remain target-attributed and evidence-backed.

## 16. Future Implementation Plan

### Phase 1

Add explicit state labels and counts. Preserve current thresholds and current
matching mathematics.

### Phase 2

Allow eligible contact-bearing candidates to reach ranking while retaining
strict acceptance as a separate label.

### Phase 3

Benchmark across proteins and analyze threshold behavior.

### Phase 4

Approve evidence-based policy and threshold changes.

### Phase 5

Update Stage 8 pass/fail semantics and documentation after scientific approval.

## 17. Open Questions Requiring Approval

- What minimum unique literature-residue recall should define eligibility?
- Should eligibility require one contact or more than one unique residue contact?
- Should precision have a minimum threshold before ranking?
- Should Jaccard remain a strict acceptance threshold, a ranking feature, or
  both?
- Should thresholds be global or target-class-specific?
- How should severe chain ambiguity be defined?
- What fields belong in locked schemas versus validation/report wrappers?
- Should `strict_science_non_pass` return a non-zero validation exit code after
  Stage 8 semantics are revised?
- Which benchmark proteins should be used before approving new thresholds?

## Inspection Notes

Files and reports inspected for this policy:

- `src/pocket_platform/matching/pocket_matcher.py`
- `src/pocket_platform/matching/residue_contact.py`
- `src/pocket_platform/orchestration/pipeline.py`
- `src/pocket_platform/ranking/scorer.py`
- `src/pocket_platform/ranking/explanation.py`
- `src/pocket_platform/schemas/matching.py`
- `src/pocket_platform/config.py`
- `src/pocket_platform/validation/stage8.py`
- `tests/matching/test_pocket_matcher.py`
- `tests/validation/test_gsk3b_stage8_end_to_end.py`
- `docs/POCKET_MATCHING.md`
- `docs/BASELINE_RANKING.md`
- `docs/GSK3B_STAGE4_POCKET_MATCHING.md`
- `docs/GSK3B_STAGE8_END_TO_END.md`
- `data/validation/gsk3b/reports/stage4/stage4_metrics.json`
- `data/validation/gsk3b/reports/stage8/stage8_metrics.json`
- `data/validation/gsk3b/reports/stage8/stage8_summary.md`

Current partial implementation:

- The matcher already preserves accepted and rejected candidate audits.
- The matcher already computes recall, precision, Jaccard, and distance
  metrics.
- The orchestrator currently allows contact-bearing threshold-failed candidates
  to reach ranking.
- Stage 8 reporting currently distinguishes strict acceptance from geometric
  validation.

Current ambiguities:

- The final approved eligibility threshold is not defined.
- The final relationship between strict acceptance and Stage 8 pass/fail
  semantics is not defined.
- Some fields are validation-wrapper fields today and may later belong in
  locked schemas after review.

This document is documentation-only and does not modify production behavior.
