# Stage 9c Policy Comparison Runner

## Purpose

Stage 9c provides a target-independent benchmark runner for comparing:

- Baseline Hard-Threshold Admission
- Recall-Driven Eligibility
- Multi-Metric Eligibility Framework, or MMEF

It consumes already-computed normalized match evidence and calls the pure Stage
9b policy evaluators. It does not run or modify the Stage 1-8 production
pipeline.

## Benchmark-Only Scope

Stage 9c does not run:

- GROBID
- Ollama
- Fpocket
- structure mapping
- matching geometry
- production ranking
- pocket merging
- grid generation
- ligand validation

It does not change production schemas, production config defaults, matching
thresholds, Stage 8 pass/fail semantics, or any Stage 1-8 behavior.

## Architecture

```text
Normalized evidence JSON
    |
    v
Evidence adapter
    |
    v
RawMatchEvidence
    |
    +--> Baseline evaluator
    +--> Recall-driven evaluator
    +--> MMEF evaluator
    |
    v
Policy comparison reports
```

Stage 9c code lives under `src/pocket_platform/evaluation/` and imports only
Stage 9b evaluation models/functions, Pydantic, and standard-library modules.

## Input Manifest

The benchmark manifest defines:

- `benchmark_id`
- target definitions
- explicit baseline thresholds
- explicit recall-driven thresholds
- explicit MMEF thresholds
- relative output root metadata

Every evidence path serialized in the manifest must be relative. Absolute paths
and parent traversal are rejected.

## Evidence Adapter

The primary input format is:

`stage9c-normalized-evidence-v1`

The normalized evidence document contains target metadata and candidate objects
with exactly the fields needed to construct Stage 9b `RawMatchEvidence`.

The adapter:

- never recomputes geometry
- never infers missing metrics
- never fabricates counts
- requires normalized evidence target metadata to match the benchmark manifest
- rejects unknown schema versions
- reports missing required fields as adapter failures
- preserves deterministic candidate ordering

Stage 4 and Stage 8 historical artifact formats are not broadly supported in
this milestone. Unknown shapes fail clearly.

## Threshold Injection

All thresholds come from the manifest or explicit caller input. Stage 9c does
not read `AppSettings`, environment variables, production defaults, or Stage 8
state.

## Policy Execution

For every candidate, Stage 9c calls:

- `evaluate_baseline_policy`
- `evaluate_recall_policy`
- `evaluate_mmef_policy`
- `compare_policies`

It does not duplicate policy logic.

## Candidate-Level Outputs

Each candidate comparison includes:

- target ID and class
- candidate ID
- literature pocket ID
- raw evidence snapshot
- baseline decision
- recall-driven decision
- MMEF decision
- agreement flag
- disagreement summary
- benchmark labels
- warnings

No ligand coordinates or retrospective ligand results are included.

## Target-Level Summaries

Per-target summaries include:

- total candidates
- contact-bearing candidate count
- per-policy eligible counts
- per-policy strict acceptance counts
- best candidate by policy using policy-specific deterministic ordering
- best recall, precision, and Jaccard by policy
- agreement/disagreement counts
- indeterminate count
- adapter failure count

`benchmark_policy_ordering` is deterministic benchmark presentation order, not
production ranking. Per-policy best-candidate fields are computed with the
corresponding policy decision first, then raw recall, precision, Jaccard, and
candidate ID as stable tie-breakers.

## Aggregate Summaries

The aggregate summary reports:

- target count
- candidate count
- per-policy eligible counts
- per-policy strict acceptance counts
- policy agreement and disagreement rates
- indeterminate rate
- per-target summaries
- per-class summaries
- benchmark status

Stage 9c does not claim statistical significance and does not state that MMEF
is better.

## Output Files

Each run writes:

- `benchmark_manifest.json`
- `candidate_policy_decisions.json`
- `candidate_policy_decisions.csv`
- `policy_comparisons.json`
- `target_policy_summaries.json`
- `target_policy_summaries.csv`
- `benchmark_policy_summary.json`
- `benchmark_policy_summary.md`
- `policy_disagreements.csv`
- `adapter_failures.json`
- `run_audit.json`

Writes are atomic. Policy decision, summary, comparison, and CSV outputs are
deterministic for the same inputs. `run_audit.json` includes a runtime timestamp
for execution audit, so that one file is intentionally run-specific.
Serialized outputs avoid absolute paths. CSV outputs retain headers even when a
row set is empty.

## Dry Run

Dry-run mode validates the manifest, resolves evidence files, reports planned
targets and output paths, and writes no final benchmark outputs.

## Strict And Non-Strict Adapter Modes

Strict adapter mode aborts the benchmark when any target evidence fails
adaptation.

Non-strict mode preserves adapter failures, skips affected targets, continues
with valid targets, and marks the benchmark partial.

## Windows CLI Examples

Dry run:

```cmd
.\.venv\Scripts\python.exe scripts\run_stage9c_policy_benchmark.py ^
  --manifest tests\fixtures\evaluation\stage9c\manifest.json ^
  --output-root tmp\stage9c ^
  --benchmark-id pilot-policy-comparison ^
  --dry-run
```

Fixture run:

```cmd
.\.venv\Scripts\python.exe scripts\run_stage9c_policy_benchmark.py ^
  --manifest tests\fixtures\evaluation\stage9c\manifest.json ^
  --output-root tmp\stage9c ^
  --benchmark-id pilot-policy-comparison ^
  --overwrite
```

## Scientific Safety

- No ligand coordinates are used.
- No expected benchmark residues are used to create production evidence.
- No target-specific hidden thresholds are used.
- No production defaults are changed.
- No policy is promoted automatically.
- Ranking scores are not probabilities.
- All rejected and indeterminate candidates remain auditable.
- `benchmark_policy_ordering` is not production ranking.

## Known Limitations

- Stage 9c supports normalized evidence JSON as the primary contract.
- Broad historical Stage 4 and Stage 8 report adaptation is not implemented.
- No real multi-protein benchmark is run in this milestone.
- No threshold optimization is performed.
- No statistical significance is computed.

## Relationship To Stage 9d

Stage 9d should run the benchmark across real multi-protein data, analyze
policy behavior by target class, and decide whether MMEF deserves promotion to
production default behavior.

## Explicit Non-Goals

- Do not modify Stage 1-8 behavior.
- Do not replace production matching.
- Do not use ligand validation for production ranking.
- Do not tune thresholds from GSK3B alone.
- Do not claim MMEF is better before benchmark evidence exists.
