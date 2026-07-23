# Stage 9d Pilot Multi-Protein Benchmark

## Pilot Overview

- Benchmark ID: stage9h-real-three-target-policy-benchmark
- Targets completed: 3/3
- Failed targets: 0
- Protein classes: 3
- Candidates: 208

## Policy Counts

- Baseline eligible: 0
- Recall-driven eligible: 5
- MMEF eligible: 0
- Baseline strict: 0
- Recall-driven strict: 0
- MMEF strict: 0
- Policy agreement rate: 0.966
- Policy disagreement rate: 0.034

## Target Results

### adrb2-3sn6

- Class: gpcr
- Technical success: yes
- Stage 8 status: technical_success_scientific_non_pass
- Evidence export: succeeded
- Stage 9c status: succeeded
- Retrospective validation: not_requested
- Normalized candidates: 106
- Baseline eligible: 0
- Recall eligible: 0
- MMEF eligible: 0
- Errors: none
- Warnings: stage8_scientific_non_pass_with_usable_evidence, missing_literature_pocket_id_placeholder_used

### dhodh-6oc0

- Class: enzyme
- Technical success: yes
- Stage 8 status: technical_success_scientific_non_pass
- Evidence export: succeeded
- Stage 9c status: succeeded
- Retrospective validation: not_requested
- Normalized candidates: 19
- Baseline eligible: 0
- Recall eligible: 1
- MMEF eligible: 0
- Errors: none
- Warnings: stage8_scientific_non_pass_with_usable_evidence, missing_literature_pocket_id_placeholder_used

### gsk3b-6ae3

- Class: kinase
- Technical success: yes
- Stage 8 status: technical_success_scientific_non_pass
- Evidence export: succeeded
- Stage 9c status: succeeded
- Retrospective validation: not_requested
- Normalized candidates: 83
- Baseline eligible: 0
- Recall eligible: 4
- MMEF eligible: 0
- Errors: none
- Warnings: stage8_scientific_non_pass_with_usable_evidence, missing_literature_pocket_id_placeholder_used

## Per-Class Observations

- enzyme: targets=1, candidates=19, MMEF eligible=0
- gpcr: targets=1, candidates=106, MMEF eligible=0
- kinase: targets=1, candidates=83, MMEF eligible=0

## Limitations And Scientific Safety

- This pilot does not calculate statistical significance.
- MMEF has not been promoted.
- No ligand coordinates were used in production ranking.
- No expected residues were used in production matching.
- benchmark_policy_ordering is not production ranking.
- Ranking scores are not probabilities.
- Bound-ligand and known-pocket outcomes are post-hoc validation only.
