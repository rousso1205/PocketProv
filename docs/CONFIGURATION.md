# Configuration

The platform uses `pydantic-settings` with nested environment variable names.
All settings are target-independent: no configuration value should encode a
specific protein, gene, PDB ID, ligand, paper, or benchmark case.

The root prefix is:

```text
POCKET_PLATFORM__
```

Nested settings use double underscores. For example:

```text
POCKET_PLATFORM__GRID__GRID_SPACING_ANGSTROM=1.5
```

## File Input Settings

- `POCKET_PLATFORM__FILE_INPUTS__MAXIMUM_PDF_SIZE_MB`: maximum size for each PDF.
- `POCKET_PLATFORM__FILE_INPUTS__MAXIMUM_STRUCTURE_SIZE_MB`: maximum size for one PDB/mmCIF.
- `POCKET_PLATFORM__FILE_INPUTS__ALLOWED_PDF_EXTENSIONS`: JSON list of PDF extensions.
- `POCKET_PLATFORM__FILE_INPUTS__ALLOWED_STRUCTURE_EXTENSIONS`: JSON list of structure extensions.
- `POCKET_PLATFORM__FILE_INPUTS__JOB_ROOT_DIRECTORY`: local directory for job artifacts.

## GROBID Settings

- `POCKET_PLATFORM__GROBID__BASE_URL`: local GROBID service URL.
- `POCKET_PLATFORM__GROBID__CONNECT_TIMEOUT_SECONDS`: connection timeout.
- `POCKET_PLATFORM__GROBID__READ_TIMEOUT_SECONDS`: parsing response timeout.
- `POCKET_PLATFORM__GROBID__RETRY_COUNT`: transient retry count; zero disables retries.

## LLM Settings

- `POCKET_PLATFORM__LLM__PROVIDER_NAME`: provider label.
- `POCKET_PLATFORM__LLM__BASE_URL`: optional compatible API base URL.
- `POCKET_PLATFORM__LLM__MODEL_NAME`: model name.
- `POCKET_PLATFORM__LLM__TIMEOUT_SECONDS`: per-request timeout.
- `POCKET_PLATFORM__LLM__RETRY_COUNT`: transient retry count; zero disables retries.
- `POCKET_PLATFORM__LLM__JSON_RESPONSE_MODE`: request JSON responses when supported.
- `POCKET_PLATFORM__LLM__MAXIMUM_ARTICLE_CHARACTERS`: maximum article text sent to the LLM.

Secrets such as API keys are intentionally absent from `.env.example`.

## Fpocket Settings

- `POCKET_PLATFORM__FPOCKET__EXECUTABLE_PATH`: path to the Fpocket executable.
- `POCKET_PLATFORM__FPOCKET__TIMEOUT_SECONDS`: maximum runtime per Fpocket call.
- `POCKET_PLATFORM__FPOCKET__EXTRA_ARGUMENTS`: JSON list of target-independent extra arguments.
- `POCKET_PLATFORM__FPOCKET__RETAIN_RAW_OUTPUT`: retain raw files for audit.

## Sequence Mapping Settings

- `POCKET_PLATFORM__SEQUENCE_MAPPING__MINIMUM_SEQUENCE_IDENTITY`: minimum chain identity.
- `POCKET_PLATFORM__SEQUENCE_MAPPING__MINIMUM_SEQUENCE_COVERAGE`: minimum aligned coverage.
- `POCKET_PLATFORM__SEQUENCE_MAPPING__MAXIMUM_EQUIVALENT_CHAIN_SCORE_DIFFERENCE`: maximum score gap for equivalent chains.

## Spatial Clustering Settings

- `POCKET_PLATFORM__SPATIAL_CLUSTERING__MEANSHIFT_BANDWIDTH_ANGSTROM`: MeanShift bandwidth after residue-to-chain mapping.
- `POCKET_PLATFORM__SPATIAL_CLUSTERING__CLUSTER_MATCH_THRESHOLD`: overlap required to match a literature pocket.
- `POCKET_PLATFORM__SPATIAL_CLUSTERING__MINIMUM_CLUSTER_SIZE`: minimum residues per spatial cluster.
- `POCKET_PLATFORM__SPATIAL_CLUSTERING__INTERFACE_CHAIN_MINIMUM_COUNT`: minimum chains for interface labels.

## Pocket Matching Settings

- `POCKET_PLATFORM__POCKET_MATCHING__RESIDUE_ATOM_CONTACT_DISTANCE_ANGSTROM`: atom-to-pocket contact distance.
- `POCKET_PLATFORM__POCKET_MATCHING__RESIDUE_CONTACT_FRACTION`: fraction of residue atoms required for contact.
- `POCKET_PLATFORM__POCKET_MATCHING__POCKET_JACCARD_THRESHOLD`: residue-set Jaccard threshold.
- `POCKET_PLATFORM__POCKET_MATCHING__MAXIMUM_RESIDUE_TO_POCKET_DISTANCE_ANGSTROM`: maximum mean residue distance.

## Pocket Merging Settings

- `POCKET_PLATFORM__POCKET_MERGING__MAXIMUM_ALPHA_SPHERE_SEPARATION_ANGSTROM`: maximum fragment separation.
- `POCKET_PLATFORM__POCKET_MERGING__MINIMUM_RESIDUE_OVERLAP`: minimum overlap for merging.
- `POCKET_PLATFORM__POCKET_MERGING__MAXIMUM_MERGED_EXPANSION_RATIO`: maximum expansion after merge.
- `POCKET_PLATFORM__POCKET_MERGING__REQUIRE_SAME_LITERATURE_POCKET`: require common literature pocket support.

## Grid Settings

- `POCKET_PLATFORM__GRID__GRID_SPACING_ANGSTROM`: default `1.5`, the alpha-sphere-derived grid spacing.
- `POCKET_PLATFORM__GRID__CONVEX_HULL_ENABLED`: remove points outside the pocket heavy-atom hull.
- `POCKET_PLATFORM__GRID__VAN_DER_WAALS_CLASH_FILTERING_ENABLED`: remove protein-clashing points.
- `POCKET_PLATFORM__GRID__CLASH_TOLERANCE_ANGSTROM`: tolerance for clash filtering; zero is valid.
- `POCKET_PLATFORM__GRID__MAXIMUM_GRID_POINTS`: safety cap for generated grid size.

## Ranking Settings

Weights are non-negative and must sum to exactly `1.0` within floating-point
tolerance:

- `POCKET_PLATFORM__RANKING__LITERATURE_RECALL_WEIGHT`
- `POCKET_PLATFORM__RANKING__CANDIDATE_PRECISION_WEIGHT`
- `POCKET_PLATFORM__RANKING__JACCARD_SIMILARITY_WEIGHT`
- `POCKET_PLATFORM__RANKING__MAPPING_QUALITY_WEIGHT`
- `POCKET_PLATFORM__RANKING__EVIDENCE_COMPLETENESS_WEIGHT`
- `POCKET_PLATFORM__RANKING__FPOCKET_SCORE_WEIGHT`
- `POCKET_PLATFORM__RANKING__DRUGGABILITY_SCORE_WEIGHT`

`POCKET_PLATFORM__RANKING__MISSING_DESCRIPTOR_POLICY` must remain
`leave_missing`. Missing Fpocket descriptors must not receive positive fallback
values.
