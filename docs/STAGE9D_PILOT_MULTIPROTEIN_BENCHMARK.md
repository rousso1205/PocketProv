# Stage 9d Pilot Multi-Protein Benchmark

## Objective

Stage 9d introduces a benchmark-only framework for running a small
multi-protein pilot over frozen Stage 8 outputs and the Stage 9c policy
comparison runner.

The pilot evaluates whether Baseline Hard-Threshold Admission,
Recall-Driven Eligibility, and the Multi-Metric Eligibility Framework (MMEF)
behave differently across protein classes. It does not promote MMEF and does
not change Stage 1-8 production behavior.

## Pilot Scope

Stage 9d supports curated targets supplied through a manifest. The recommended
pilot classes are:

- kinase
- cofactor-binding enzyme or protease
- GPCR or allosteric target

Reusable Stage 9d code must remain target-independent. Target names, gene
symbols, structures, papers, and validation files belong in manifests and
fixtures.

## Required Target Files

Each target definition contains:

- target ID
- target name
- optional gene symbol
- target class
- structure path
- article path
- optional preferred ligand residue name
- expected site type
- benchmark split
- frozen Stage 8 output path
- optional normalized-evidence path
- optional retrospective-validation path
- enabled flag
- notes

Serialized paths must be relative. Absolute paths and parent traversal are
rejected.

## Frozen-Output Mode

Frozen-output mode is the implemented Stage 9d path.

It:

- reads existing Stage 8 artifacts;
- exports normalized Stage 9c evidence;
- runs Stage 9c policy comparison;
- optionally reads retrospective validation after production outputs are frozen.

It does not run GROBID, Ollama, Docker, Fpocket, matching geometry, ranking, or
grid generation.

## Execution Mode

Execution mode is reserved for a future adapter that invokes the existing
Stage 8 CLI or approved production orchestration entry point. Stage 9d must not
copy Stage 8 scientific logic.

## Evidence Export

The Stage 8 evidence exporter reads frozen:

- `stage8_metrics.json`
- `pipeline_state.json`

The exporter requires:

- candidate ID
- literature pocket ID
- matched unique residue count
- total unique literature residue denominator
- candidate residue count
- valid contact count
- literature recall
- precision
- Jaccard
- minimum, median, and maximum contact distance
- mapping provenance completeness
- evidence provenance completeness
- fatal ambiguity flag
- chain ambiguity flag
- rejection reasons

Missing required fields fail the target adaptation. The exporter never reruns
geometry, recomputes contact distances, infers missing metrics, or fabricates
counts.

Stage 8 scientific non-pass is allowed when technical success is true and
usable match audits exist. The status is recorded as a warning rather than
treated as an automatic technical failure.

## Stage 9c Integration

Stage 9d delegates policy comparison to the existing Stage 9c runner. It does
not duplicate Baseline, Recall-Driven, MMEF, or summary-calculation logic.

## Retrospective Validation Boundary

Retrospective validation is optional and post-hoc. Ligand coordinates and known
pocket labels may be read only after production outputs are frozen. They are
never passed back into production matching, ranking, or grid generation.

## Output Files

Each run writes:

- `pilot_manifest.json`
- `target_results.json`
- `target_results.csv`
- `pilot_benchmark_summary.json`
- `pilot_benchmark_summary.md`
- `policy_comparison_summary.json`
- `policy_disagreements.csv`
- `evidence_export_failures.json`
- `target_failures.json`
- `run_audit.json`

Each target directory contains:

- `normalized_evidence.json`
- `policy_results/`
- `retrospective_validation_summary.json`
- `target_summary.md`

Writes are atomic. CSV files preserve headers. Runtime audit timestamps are
run-specific.

## Failure Semantics

Strict target mode aborts when any target fails.

Non-strict mode records target failures, continues remaining targets, and marks
the benchmark partial.

Failure categories include:

- missing_input
- stage8_technical_failure
- stage8_scientific_non_pass
- evidence_export_failure
- unsupported_stage8_artifact
- policy_benchmark_failure
- retrospective_validation_unavailable
- invalid_manifest
- execution_mode_unsupported
- another_explicit_category

## Windows CLI Examples

Dry run:

```cmd
.\.venv\Scripts\python.exe scripts\run_stage9d_pilot_benchmark.py ^
  --manifest tests\fixtures\evaluation\stage9d\manifest.json ^
  --output-root tmp\stage9d ^
  --benchmark-id pilot-fixture ^
  --dry-run
```

Fixture pilot:

```cmd
.\.venv\Scripts\python.exe scripts\run_stage9d_pilot_benchmark.py ^
  --manifest tests\fixtures\evaluation\stage9d\manifest.json ^
  --output-root tmp\stage9d ^
  --benchmark-id pilot-fixture ^
  --overwrite
```

## Scientific Safety

- No ligand coordinates are used in production ranking.
- No expected residues are used in production matching.
- MMEF has not been promoted.
- benchmark_policy_ordering is not production ranking.
- Ranking scores are not probabilities.
- No thresholds are tuned from GSK3B alone.
- No policy superiority is claimed from this pilot.

## Interpretation Limitations

Stage 9d does not calculate statistical significance. It is a pilot execution
framework for checking data flow, target coverage, policy disagreement, and
failure behavior before a larger benchmark.

## Criteria For Stage 9e

Expand to Stage 9e only after:

- frozen Stage 8 outputs are available for multiple protein classes;
- normalized evidence export succeeds without missing required metrics;
- retrospective validation remains clearly post-hoc;
- policy comparison reports are reproducible;
- no production Stage 1-8 behavior changes are needed.
