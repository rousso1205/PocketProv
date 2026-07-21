# GSK3B Stage 8 End-to-End Validation

Stage 8 validates the real production orchestration path for the GSK3B Morin
example. It is intentionally a thin wrapper around `AnalysisPipeline`; it must
not become a second scientific pipeline.

## Scope

Stage 8 runs:

- preflight checks before scientific job creation;
- original PDF and PDB registration;
- GROBID parsing and article cleaning;
- LLM relevance, extraction, attribution, and strict refinement;
- explicit orchestration fallback when validated refinement output is unusable;
- structure parsing and sequence mapping;
- spatial clustering;
- Docker-backed Fpocket execution in the new job workspace;
- Fpocket parsing, matching, merging, descriptor normalization, and ranking;
- selected-pocket grid generation and export;
- complete report and validation sidecars.

It does not run retrospective ligand validation by default. Bound ligand
coordinates are not used for production ranking.

## Refinement Fallback Policy

The core `LiteratureRefinementStage` remains strict: malformed output and
provider timeouts are still failures at the refinement boundary. Stage 8 adds a
validation-runner policy that may explicitly continue with deterministic,
target-attributed residues when refinement produces no usable result, including
an LLM timeout. Reports record this as orchestration-owned fallback state using
`refinement_stage_status`, `refinement_output_usable`,
`fallback_policy_invoked`, `fallback_policy_name`, `fallback_reason`, and
`fallback_source_stage`.

## Matching Admission

Stage 8 distinguishes strict accepted literature-to-Fpocket matches from
diagnostic rankable candidates. Candidates that have measurable
literature-residue contact evidence but fail a hard acceptance threshold, such
as Jaccard similarity, are preserved with their rejection reason and may be
ranked as `threshold_failed_ranked_candidates`. Candidates with zero residue
contacts, missing alpha spheres, or a zero literature denominator remain
non-rankable. Matching thresholds and distance calculations are unchanged.

Stage 8 reports these concepts separately:

- `matching_pocket_count` / `strict_acceptance_passed`: candidates that passed
  all configured production matching criteria.
- `rankable_geometric_match_count` / `geometric_validation_success`: candidates
  with measurable literature-residue contact evidence that reached ranking,
  selected-pocket resolution, and grid generation.

A run may therefore have `technical_success: yes` and
`geometric_validation_success: yes` while still reporting
`scientific_validation_passed: no` when strict production acceptance fails, for
example because every contact-bearing candidate is below the configured Jaccard
threshold. This is an explicit validation result, not a threshold adjustment.

## Outputs

The validation runner writes user-facing sidecars to:

`data/validation/gsk3b/reports/stage8/`

- `preflight.json`
- `pipeline_state.json`
- `job_manifest.json`
- `stage8_metrics.json`
- `stage8_summary.md`
- `complete_report.json`
- `complete_report.md`

The production job workspace preserves registered inputs, raw GROBID and
Fpocket output, parsed candidates, matching and merge records, ranking output,
grid exports, a docking box, and a Vina config.

## Preflight

Preflight checks input files, report and job-root writability, GROBID, Ollama,
the configured Ollama model, Docker, and the configured Fpocket Docker image.
If preflight fails, no scientific job is created and only `preflight.json` is
written.

## Running

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage8_end_to_end.py
```

Useful local settings:

```powershell
set POCKET_PLATFORM__LLM__BASE_URL=http://localhost:11434
set POCKET_PLATFORM__LLM__MODEL_NAME=qwen3:1.7b
set POCKET_PLATFORM__LLM__TIMEOUT_SECONDS=300
set POCKET_PLATFORM__FPOCKET__RUNNER_MODE=docker
```

Ranking scores are scores, not probabilities. Post-hoc expected-residue metrics
are labeled as validation metrics and are computed only after production outputs
are frozen.
