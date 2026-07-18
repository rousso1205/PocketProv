# Legacy Migration

The `src/binding_pocket/` package, root `app.py`, and legacy tests
`tests/test_extractor.py` and `tests/test_matcher.py` are retained temporarily
as migration reference material. They are not current production code for
`pocket_platform`.

## Why It Is Retained

The legacy prototype captures early experiments around residue extraction,
simple structure parsing, pocket ranking, report fields, and Streamlit
visualization. Some tests also encode useful edge cases, including
comparison-protein residue rejection, fragmented pocket merging, chain
ambiguity, and denominator cleanup.

## Ideas That May Be Migrated

- Regression examples for residue-like false positives.
- Test cases for comparison-protein residue rejection.
- Test cases for chain ambiguity and interface pockets.
- Report-field expectations for auditability.
- Visualization concepts after the MVP visualization milestone begins.

All migrated behavior must be rewritten against the locked `pocket_platform`
schemas, configuration, and module boundaries.

## Patterns That Must Not Be Reused

- Fixed-radius pocket approximations as production geometry.
- Ranking defaults that assign positive value to missing Fpocket descriptors.
- Direct PDF text extraction as a substitute for the GROBID workflow.
- Silent chain disambiguation.
- Streamlit UI code mixed with scientific logic.
- Reports built from ad hoc dictionaries instead of schema-validated models.

## Repository Rule

New `pocket_platform` code must not import from or depend on `src/binding_pocket`.
The legacy package is isolated reference material only. If a useful idea is
migrated, it must be reimplemented in `src/pocket_platform/` with deterministic
tests and current schema contracts.

## Deletion Conditions

Delete the legacy prototype once equivalent `pocket_platform` milestones exist
for:

- literature extraction and refinement;
- structure parsing and residue mapping;
- Fpocket parsing and pocket matching;
- pocket merging;
- reporting;
- visualization.

Before deletion, migrate any still-useful regression cases into the appropriate
`tests/` subpackages.
