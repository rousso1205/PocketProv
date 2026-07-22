# Stage 9a Multi-Metric Eligibility Framework

## 1. Current Production Pipeline

The current platform runs a literature-guided pocket prioritization workflow:

```text
Scientific PDF
    |
    v
GROBID structured text
    |
    v
LLM relevance and residue extraction
    |
    v
Deterministic residue filtering
    |
    v
Clause-level target attribution
    |
    v
Literature refinement with auditable fallback
    |
    v
Structure parsing
    |
    v
Sequence-aware residue mapping
    |
    v
Fpocket geometric candidate detection
    |
    v
Literature-to-Fpocket matching
    |
    v
Pocket merging, descriptor normalization, and ranking
    |
    v
Selected-pocket grid generation
```

Stage 9a does not change this pipeline. It defines how to compare candidate
admission strategies beside the existing workflow without changing Stage 1-8
behavior.

## 2. Baseline Hard-Threshold Admission

Baseline Hard-Threshold Admission is the article-style admission policy and the
primary baseline for comparison.

It uses:

- mapped literature residues
- residue heavy-atom contact with real Fpocket alpha spheres
- configured residue contact fraction
- configured Jaccard threshold
- configured residue-to-pocket distance limits

Conceptually:

```text
Mapped literature residue contact
    |
    v
Jaccard and distance thresholds passed?
    |-- yes --> admitted strict match
    |-- no  --> rejected candidate
```

This policy is conservative and easy to audit. Its main risk is rejecting true
pockets when papers mention only a sparse subset of the full geometric cavity.

## 3. Recall-Driven Eligibility

Recall-Driven Eligibility is an ablation policy. It evaluates how much
performance is gained or lost when unique literature-residue recall is treated
as the dominant admission signal.

Conceptually:

```text
Mapped literature residue contact
    |
    v
Unique literature-residue recall sufficient?
    |-- yes --> eligible candidate
    |-- no  --> rejected candidate
```

This policy is useful for testing sensitivity to sparse literature evidence. It
is not proposed as the final production default because high recall alone can
admit oversized or nonspecific pockets.

## 4. Multi-Metric Eligibility Framework

The Multi-Metric Eligibility Framework, or MMEF, is the proposed experimental
admission framework.

MMEF does not replace matching, ranking, or grid generation. It consumes raw
match evidence already produced by the pipeline and applies an explicit
multi-signal eligibility interpretation.

MMEF considers:

- geometric contact evidence
- unique literature-residue recall
- candidate precision
- Jaccard similarity
- mapping quality
- ambiguity status
- evidence provenance completeness
- residue-to-pocket distance metrics
- candidate geometry validity

Jaccard remains a valuable metric, but MMEF does not assume that Jaccard alone
should be the universal pre-ranking gate for all protein classes.

## 5. Raw Match Evidence Required By All Policies

All admission policies must use the same upstream evidence:

- Fpocket candidate ID
- Fpocket candidate residue set
- Fpocket alpha spheres
- mapped literature residue identities
- mapped residue chain IDs
- residue insertion codes
- residue heavy-atom coordinates
- per-residue contact fractions
- minimum residue-to-alpha-sphere distances
- unique literature-residue denominator
- matched unique literature-residue count
- literature recall
- candidate precision
- Jaccard similarity
- mean, median, and maximum residue-to-pocket distances
- mapping confidence
- ambiguity status
- evidence spans
- provenance for generated artifacts
- rejection reasons

No policy may infer missing residues, invent missing metrics, use ligand
coordinates for production admission, or silently resolve chain ambiguity.

## 6. Candidate State Model

### Detected Candidate

An Fpocket candidate parsed from real Fpocket output. It has geometric
descriptors, residues, alpha spheres, and source artifacts.

### Contact-Bearing Candidate

A detected candidate with at least one valid mapped literature-residue contact
to real Fpocket alpha spheres.

### Geometrically Eligible Candidate

A contact-bearing candidate that satisfies an admission policy's minimum
eligibility requirements. Under MMEF, this may combine recall, precision,
distance, mapping quality, ambiguity, and provenance.

### Strict Literature Match

A geometrically eligible candidate that also satisfies strict configured
overlap and distance requirements. In the baseline policy, this generally means
the hard Jaccard and contact thresholds are passed.

### Selected Ranked Candidate

The top-ranked candidate after eligible candidates proceed through merging,
descriptor normalization, and explainable ranking.

### Retrospectively Ligand Validated Candidate

A selected ranked candidate evaluated against known ligand coordinates only
after production outputs are frozen. This state is validation-only and cannot
influence production ranking.

## 7. Scientific Safety Rules

- Keep Stage 1-8 behavior unchanged during Stage 9a.
- Keep Baseline Hard-Threshold Admission as the production baseline.
- Treat MMEF as an experimental benchmark policy until multi-protein evidence
  supports promotion.
- Do not lower thresholds based on GSK3B alone.
- Do not add protein-specific exceptions.
- Do not use benchmark expected residues during production matching or ranking.
- Do not use ligand coordinates for production ranking, matching, merging, or
  grid selection.
- Preserve all rejected candidate audits and rejection reasons.
- Preserve accepted residue evidence spans and target attribution.
- Keep ranking scores labelled as scores, not probabilities.
- Keep strict literature acceptance distinct from geometric eligibility.
- Preserve ambiguous mappings rather than silently selecting one chain.
- Missing scientific values remain missing.

## 8. Benchmark Comparison Protocol

For each benchmark protein, run the same upstream pipeline to produce raw match
evidence. Then evaluate admission strategies side by side:

```text
Raw match evidence
    |
    +--> Baseline Hard-Threshold Admission
    |
    +--> Recall-Driven Eligibility
    |
    +--> Multi-Metric Eligibility Framework
    |
    v
Policy comparison report
```

The comparison must record:

- which candidates each policy admits
- which candidates each policy rejects
- whether the selected candidate differs by policy
- whether strict acceptance and geometric eligibility disagree
- which evidence components drive each decision
- whether retrospective ligand validation agrees with selected candidates

Benchmark residues and ligand coordinates may be used only after production
outputs are frozen and must be labelled as validation data.

## 9. Required Benchmark Protein Classes

The benchmark should include diverse target classes:

- kinase ATP-site protein
- protease
- GPCR
- allosteric pocket
- multimeric or interface pocket
- shallow surface pocket

Additional useful cases include:

- homomeric proteins with equivalent chains
- proteins with insertion codes
- proteins with sparse literature residue evidence
- proteins with complete ligand-contact residue tables
- proteins where Fpocket fragments one functional site
- proteins where Fpocket merges nearby but distinct sites

## 10. Required Metrics

For every policy and every protein, report:

- top-1 recovery
- top-3 recovery
- unique literature-residue recall
- candidate precision
- Jaccard similarity
- ligand coverage in retrospective validation
- false-positive behavior
- chain and residue ambiguity
- provenance completeness

Additional useful metrics:

- matched unique residue count
- literature residue denominator
- contact-bearing candidate count
- geometrically eligible candidate count
- strict literature match count
- rank position of the retrospectively ligand-supported candidate
- minimum and median residue-to-pocket distance
- selected grid point count
- docking-box ligand coverage

## 11. Promotion Criteria For MMEF

MMEF should not become the production default unless benchmark evidence shows
that it:

- improves top-1 or top-3 recovery across multiple protein classes
- does not materially increase false-positive selections
- preserves or improves retrospective ligand coverage
- handles sparse literature residue sets better than the baseline
- remains interpretable through explicit evidence components
- preserves complete auditability
- generalizes beyond GSK3B
- avoids protein-specific threshold tuning
- keeps strict acceptance and geometric eligibility distinct

Promotion requires scientific approval after benchmark review. Until then, MMEF
must remain experimental or benchmark-mode behavior.

## 12. Running MMEF Alongside The Existing Pipeline

MMEF should operate as a sidecar evaluator:

```text
Existing Stage 1-8 pipeline
    |
    v
Raw match audits
    |
    +--> existing production interpretation
    |
    +--> MMEF benchmark interpretation
```

This means:

- no changes to GROBID, LLM extraction, filtering, attribution, or refinement
- no changes to structure parsing or sequence mapping
- no changes to Fpocket execution or parsing
- no changes to contact geometry calculations
- no changes to ranking formula
- no changes to grid mathematics
- no changes to ligand-validation boundaries

Future implementation should add explicit benchmark outputs rather than
changing existing field meanings. For example:

- `baseline_hard_threshold_result`
- `recall_driven_eligibility_result`
- `mmef_result`
- `policy_comparison_summary`

Existing fields such as strict accepted match counts should retain their
current meaning.

## 13. Open Questions Requiring Approval

- What benchmark proteins should be selected first?
- What minimum unique recall should MMEF require?
- Should MMEF require more than one unique contact-bearing residue?
- What precision threshold, if any, should be required before ranking?
- Should Jaccard be a hard condition, a ranking feature, or both?
- How should severe chain ambiguity be defined?
- Which MMEF outputs belong in locked schemas versus validation sidecars?
- What false-positive definition should be used when ligand validation is
  unavailable?
- What statistical test or decision rule should determine whether MMEF
  outperforms the baseline?
- When should MMEF be eligible for production default promotion?

## Stage 9a Scope Statement

This document is a design milestone only. It does not implement MMEF, change
thresholds, alter production matching behavior, change schemas, modify tests,
or change Stage 1-8 behavior.
