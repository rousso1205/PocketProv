# Validation Adapter Helpers

The `pocket_platform.validation` package contains target-independent helpers for
real validation runners. These helpers are not a second scientific pipeline.
They adapt already validated production-stage outputs into runner-specific audit
files and resilience policies.

## Refinement Preservation Policy

`refinement_policy.apply_refinement_preservation_policy` is an explicit
orchestration policy for validation runs. It may be invoked after the core
`LiteratureRefinementStage` returns an output that is syntactically valid but
not usable as authoritative refinement state.

The policy keeps the core refiner strict:

- the LLM refinement stage still validates provider output;
- rejected mentions remain application-owned audit records;
- fallback is selected by orchestration, not by the LLM model;
- accepted mentions are restored only from prior target-attribution output;
- comparison-protein and artifact rejections are copied unchanged.

## Selected-Pocket Grid Adapter

`grid_selection` resolves a frozen ranked result to:

- a `SelectedPocketReference`;
- selected Fpocket candidates;
- selected alpha spheres;
- selected pocket heavy atoms;
- complete protein heavy atoms.

It supports both merged and unmerged selected pockets. It does not fabricate a
one-component `MergedPocket`, rerank candidates, change grid mathematics, or use
bound ligands.

## Stage 8 Use

Stage 8 should call these helpers from a thin validation runner around the
production orchestrator. The runner may write additional sidecar files such as
`preflight.json`, `pipeline_state.json`, `stage8_metrics.json`, and human-readable
Markdown summaries without weakening the locked scientific schemas.
