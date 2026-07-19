# Orchestration

This milestone adds a baseline end-to-end analysis orchestrator. It wires
existing modules together without implementing Streamlit, visualization, P2Rank,
conservation, ligand validation, or docking.

## Stage Order

The baseline pipeline records these stages in order:

1. validate and register inputs
2. parse PDFs with GROBID
3. clean article text
4. assess paper relevance
5. extract literature pockets
6. deterministic residue filtering
7. clause-level target attribution
8. refinement
9. parse protein structure
10. sequence-aware mapping
11. spatial clustering/interface resolution
12. run and parse Fpocket
13. match literature pockets to Fpocket candidates
14. evaluate and apply eligible merges
15. normalize descriptors
16. rank candidates
17. generate final grid
18. export complete report

Each stage records:

- stage name
- status
- start time
- end time
- duration
- artifacts produced
- warnings
- errors
- skipped reason when applicable

## Dependency Injection

`PipelineDependencies` accepts injected implementations for service and stage
boundaries. Tests can provide fake GROBID, LLM, Fpocket, matching, or grid
stages. The default path connects the current local modules and never hard-codes
external service instances.

## Failure Behavior

Required stage failure stops downstream execution. Partial outputs remain in the
pipeline state. Downstream stages are recorded as skipped with the failed
upstream stage as the reason. The pipeline does not fabricate downstream
results.

Stage failures are wrapped in `StageExecutionError` internally and recorded in
the stage audit. The public pipeline result preserves the partial state rather
than discarding it.

## Reporting

When the full pipeline completes, the result builder creates a locked
`CompletePocketReport`. The report preserves:

- artifact manifest
- rejected residues
- ambiguous mappings
- pocket matches
- merge decisions
- merged pockets
- grid results
- generated export files
- warnings

Summary counts are supplied by the report builder and validated by the locked
report schema.

Ranking explanations are preserved in the orchestration state. The current
locked report schema has no dedicated field for ranking explanations, so this is
an adapter gap for a future schema version.

## Adapter Gaps

The locked `GridGenerationResult` currently requires a `MergedPocket` as its
source pocket. The baseline orchestrator therefore generates grids only when the
selected ranked candidate is a merged pocket. Unmerged candidate grid generation
requires a future schema extension or a separate wrapper.

The GROBID client already returns cleaned structured text, so the separate
cleaning stage records that artifact and warnings rather than reparsing the raw
PDF.

Next schema revision should address:

- Allow `GridGenerationResult` to reference either a merged or unmerged selected
  pocket.
- Add a dedicated ranking-explanation field to `CompletePocketReport`.

## Scientific Boundaries

The orchestrator does not use bound ligands for production ranking. It does not
add P2Rank, conservation, docking, Streamlit, or visualization. Ranking scores
remain labelled `score_not_probability` and are not biological probabilities.
