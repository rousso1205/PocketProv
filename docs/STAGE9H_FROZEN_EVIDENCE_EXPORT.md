# Stage 9h Frozen Evidence Export

Stage 9h consumes frozen Stage 8 diagnostic outputs and adapts their match audits into
benchmark-only normalized evidence. It does not rerun Stage 8 and does not modify
production matching, ranking, Fpocket parsing, grid generation, or policy thresholds.

## Adapter Provenance Gap

The real frozen Stage 8 outputs for the first three pilot targets preserved candidate
match metrics, Fpocket candidate IDs, residue contacts, mapping quality, evidence
completeness, and rejection reasons. Some diagnostic match-audit records did not preserve
a literature pocket ID in the normalized location expected by the Stage 9d benchmark
adapter.

This is an adapter provenance gap, not a new scientific decision.

## Literature Pocket ID Policy

The exporter uses deterministic known locations only:

- `match_result.literature_pocket_id`
- `match_result.literature_pocket.pocket_id`
- `match_result.literature_pocket.literature_pocket_id`
- `audit.literature_pocket_id`
- `audit.literature_pocket.pocket_id`
- `audit.literature_pocket.literature_pocket_id`

If a real ID is found, it is preserved as:

- `literature_pocket_id`
- `real_literature_pocket_id`

If no real ID is present but candidate metrics are otherwise valid, the exporter uses a
deterministic target-local placeholder:

```text
unknown_literature_pocket:<target_id>
```

The placeholder is recorded as:

- `literature_pocket_id`
- `placeholder_literature_pocket_id`

and the export result records this warning:

```text
missing_literature_pocket_id_placeholder_used
```

## Non-Goals

The exporter does not:

- infer pocket IDs from free text;
- alter recall, precision, Jaccard, or contact metrics;
- change policy thresholds;
- use ligand coordinates;
- use post-hoc expected residues in production matching;
- promote MMEF to production default.

## Failure Conditions

Evidence export still fails when core evidence is absent, including:

- missing candidate ID;
- missing match metrics object;
- missing recall, precision, or Jaccard fields required by policy evaluators;
- no constructible candidate records.

Ranking scores remain scores, not probabilities. Bound ligands remain retrospective
validation only.
