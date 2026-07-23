# Stage 9c Policy Comparison Benchmark

- Benchmark ID: policy_results
- Benchmark status: technical_success
- Technical success: yes
- Scientific interpretation ready: yes
- Targets: 1
- Candidates: 83
- Ordering label: benchmark_policy_ordering

## Policy Eligibility Counts

- Baseline eligible: 0
- Recall-driven eligible: 4
- MMEF eligible: 0

## Strict Acceptance Counts

- Baseline strict: 0
- Recall-driven strict: 0
- MMEF strict: 0

## Agreement

- Agreement rate: 0.952
- Disagreement rate: 0.048
- Indeterminate rate: 0.000

## Per-Target Summary

| Target | Class | Candidates | Baseline Eligible | Recall Eligible | MMEF Eligible |
| --- | --- | ---: | ---: | ---: | ---: |
| gsk3b-6ae3 | kinase | 83 | 0 | 4 | 0 |

## Per-Class Summary

| Class | Targets | Candidates | Baseline Eligible | Recall Eligible | MMEF Eligible |
| --- | ---: | ---: | ---: | ---: | ---: |
| kinase | 1 | 83 | 0 | 4 | 0 |

## Adapter Failures

- None

## Scientific Caveats

- Stage 9c compares policies only; it does not claim MMEF is better.
- Ranking scores are not probabilities.
- No ligand coordinates were used.
- No production Stage 1-8 behavior was modified.
- `benchmark_policy_ordering` is not production ranking.
