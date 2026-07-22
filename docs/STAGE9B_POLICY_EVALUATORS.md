# Stage 9b Policy Evaluators

## Scope

Stage 9b adds a pure benchmark-evaluation package for comparing matching
admission policies. It does not modify the Stage 1-8 production pipeline,
matching thresholds, matching geometry, ranking, merging, grid generation,
ligand validation, production schemas, or configuration defaults.

The package is intentionally separate from the production matcher and Stage 8
orchestration:

```text
src/pocket_platform/evaluation/
    __init__.py
    models.py
    policy.py
```

The evaluators consume already-computed raw match evidence and return
deterministic benchmark decisions.

## Architecture

```text
Existing matcher
    |
    v
Raw match evidence
    |
    +--> Baseline Hard-Threshold Admission evaluator
    |
    +--> Recall-Driven Eligibility evaluator
    |
    +--> Multi-Metric Eligibility Framework evaluator
    |
    v
PolicyComparison
```

Stage 9b does not implement adapters from `PocketMatchResult`, Stage 8 state,
or serialized reports. Those adapters belong in Stage 9c.

## Raw Evidence Contract

`RawMatchEvidence` is manually constructible and target-independent. It records:

- candidate and literature-pocket IDs
- unique matched and total literature residue counts
- candidate residue count
- valid contact count
- unique recall
- precision
- Jaccard
- minimum, median, and maximum contact distances
- mapping provenance completeness
- evidence provenance completeness
- unresolved fatal ambiguity
- chain ambiguity
- existing match rejection reasons

It intentionally contains no ligand coordinates, retrospective ligand results,
file paths, service clients, or pipeline state.

## Policy Semantics

### Baseline Hard-Threshold Admission

The baseline evaluator models conservative article-style admission. It requires
valid contacts, recall, precision, Jaccard, distance, provenance, and absence of
fatal ambiguity according to explicitly supplied thresholds.

For this evaluator:

- `eligible_for_ranking` is true only when strict baseline admission passes.
- `strictly_accepted` equals `passed`.
- Low-Jaccard candidates are rejected even when recall is high.

### Recall-Driven Eligibility

The recall-driven evaluator is an ablation policy. It requires valid contact,
minimum unique recall, required provenance, and no fatal ambiguity. It does not
require Jaccard or precision for ranking eligibility.

Jaccard and precision remain recorded in the evidence snapshot. A candidate may
therefore be rankable while not strictly accepted.

### Multi-Metric Eligibility Framework

The MMEF evaluator is the proposed benchmark policy. It requires valid contact,
minimum unique recall, minimum precision, acceptable contact distance, required
provenance, and no fatal ambiguity.

Jaccard is evaluated for strict acceptance but is not the sole ranking
eligibility gate. A candidate may therefore have:

```text
eligible_for_ranking = true
strictly_accepted = false
candidate_state = rankable_geometric
```

This is not a claim that the candidate is biologically correct. It is a
benchmark admission decision.

## Decision Trace

Every `PolicyDecision` contains a deterministic `decision_trace`. Each trace
record includes:

- criterion
- observed value
- required condition
- pass/fail result
- explanation

Reasons and failed criteria are sorted deterministically.

## Threshold Injection

Evaluators require explicit `PolicyThresholds`. They do not read:

- global `AppSettings`
- environment variables
- configuration defaults
- Stage 8 state
- files
- network services

This keeps benchmark behavior reproducible and isolated.

## Pass Semantics

`PolicyDecision.passed` means only:

```text
the candidate passed this policy evaluator's admission rule
```

It does not mean:

- biological correctness
- ligand validation success
- Stage 8 success
- production pipeline success
- probability, confidence, or likelihood

Ranking scores remain scores, not probabilities.

## No Production Integration Yet

Stage 9b does not replace current matching behavior. It does not change:

- `pocket_platform.matching`
- `pocket_platform.orchestration`
- `pocket_platform.validation.stage8`
- `pocket_platform.ranking`
- `pocket_platform.grid`
- locked schemas
- production configuration defaults

Future Stage 9c work may add adapters that convert serialized matching reports
or `PocketMatchResult` records into `RawMatchEvidence`.

## No Ligand Leakage

Policy evaluators do not accept ligand coordinates or retrospective ligand
validation results. Ligand validation remains a separate post-hoc analysis
after production outputs are frozen.

## Example Usage

```python
from pocket_platform.evaluation import (
    PolicyThresholds,
    RawMatchEvidence,
    evaluate_mmef_policy,
)

evidence = RawMatchEvidence(
    candidate_id="pocket81",
    literature_pocket_id="literature-pocket-1",
    matched_unique_residue_count=8,
    total_unique_literature_residue_count=8,
    candidate_residue_count=25,
    valid_contact_count=8,
    unique_recall=1.0,
    precision=0.32,
    jaccard=0.151,
    minimum_contact_distance=0.0,
    median_contact_distance=1.2,
    maximum_contact_distance=4.0,
    mapping_provenance_complete=True,
    evidence_provenance_complete=True,
    unresolved_fatal_ambiguity=False,
    chain_ambiguity=False,
)

thresholds = PolicyThresholds(
    minimum_unique_recall=0.75,
    minimum_precision=0.20,
    minimum_jaccard=0.50,
    maximum_contact_distance=12.0,
    minimum_valid_contact_count=1,
)

decision = evaluate_mmef_policy(evidence=evidence, thresholds=thresholds)
```

The example requires no Stage 8 imports and no real external services.

## Known Limitations

- No adapters from production match objects are included.
- No benchmark runner is included.
- No statistical comparison across proteins is included.
- Threshold values must be supplied by the caller and are not endorsed by this
  milestone.
- MMEF remains benchmark-only until multi-protein evidence supports promotion.

## Next Milestone

Stage 9c should implement a benchmark runner or adapter layer that converts
existing serialized match reports into `RawMatchEvidence`, runs all evaluators
side by side, and writes comparison reports without changing production
pipeline behavior.
