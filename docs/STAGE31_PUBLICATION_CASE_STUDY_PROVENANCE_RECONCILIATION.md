# Stage 31 Publication Case-Study Provenance Reconciliation

Stage 31 reconciles publication-facing runtime and provenance metadata for
isolated case-study packages after failed historical attempts have been
superseded by successful final artifacts.

This is a metadata repair milestone only. It does not rerun GROBID, LLM
extraction, Fpocket, mapping, matching, ranking, grid generation, or
retrospective validation.

## Scope

The initial reconciliation covers:

- `data/publication/case_studies/bace1-7b1e`
- `data/publication/case_studies/mapt-8uq7`

The current final artifacts remain the source of truth. Historical failed
runtime records are retained, but they are explicitly marked as historical,
superseded, or consistent with the final artifact state.

## Reconciled Artifacts

For each case, Stage 31 writes:

- `runtime_summary.json`
- `provenance_reconciliation.json`
- `case_study_summary.json`
- `case_study_report.md`

The scientific artifact files are checked by SHA-256 before and after
reconciliation and must remain unchanged:

- `matching/evidence_geometry_summary.json`
- `matching/evidence_geometry_metrics.json`
- `ranking/ranking_summary.json`
- `ranking/ranking_table.json`
- `grid/grid_summary.json`
- `grid/grid_points.json`
- `grid/docking_box.json`
- `validation/validation_summary.json`

## Scientific Invariants

Stage 31 must not change:

- selected pockets
- ranking scores
- overlap metrics
- grid coordinates or dimensions
- validation ligand coverage
- ligand-best candidate
- leakage-audit outcomes

It also does not convert a diagnostic scientific outcome into a success. For
BACE1/7B1E, the reconciled package must continue to report `pocket20` as the
production selected pocket and `pocket4` as the retrospective ligand-best
candidate.

## Publication Interpretation

BACE1/7B1E remains a diagnostic limitation case: the final workflow completed,
but the literature-selected pocket differs from the ligand-best pocket.

MAPT/8UQ7 remains a noncanonical fibril/cleft stress-test case: the final
workflow completed and retrospective validation is concordant with the selected
pocket.

## Command

```cmd
.\.venv\Scripts\python.exe scripts\reconcile_publication_case_study_provenance.py
```

Specific case-study configs can be passed with repeated `--config` arguments.

## Completion

Stage 31 is complete when:

- final artifact statuses are recorded;
- historical failures are explicitly marked;
- publication reports include provenance reconciliation;
- scientific output hashes are unchanged;
- tests, Ruff, and MyPy pass.
