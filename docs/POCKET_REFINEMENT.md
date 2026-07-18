# Pocket Refinement

The literature pocket refinement stage cleans and reorganizes raw literature
extraction results after deterministic residue filtering and clause-level
target attribution.

## Inputs

- requested target identity;
- cleaned `StructuredArticle`;
- initial `LiteratureExtractionResult`;
- accepted mentions from prior filtering/attribution;
- rejected mentions from prior filtering/attribution;
- injected provider-independent `LLMClient`.

## Output

The schema output is `LiteratureRefinementResult`.

Because the locked schema does not currently contain a change-log field,
`LiteratureRefinementStage.change_log` stores a sidecar list of
`RefinementChange` records after a successful call.

## Refinement Rules

Allowed changes:

- remove unsupported residues;
- add residues explicitly stated in the article but missed by initial
  extraction;
- merge duplicate descriptions of the same literature-defined pocket;
- split clearly distinct pockets that were incorrectly combined;
- reject PPI-only sites, DNA/RNA-binding sites, unrelated catalytic regions,
  and comparison-protein pockets.

Required preservation:

- all previously rejected artifacts and comparison-protein residues;
- exact evidence span for every accepted residue;
- source section;
- source notation;
- chain only when explicitly stated.

The stage must not add residues from general knowledge. It must not use PDB
coordinates, Fpocket output, pocket matching, spatial clustering, or Streamlit
orchestration.

## Change Log

Allowed change types:

- `residue_added`;
- `residue_removed`;
- `duplicate_pocket_merged`;
- `pocket_split`;
- `pocket_rejected`.

Each entry includes a short description and an optional related mention or
pocket ID.

## Error Handling

Malformed provider output gets one schema-repair retry. The first invalid
response is kept only in memory and is not persisted by default.

## Limitations

This module is literature-only refinement. It does not perform PDB parsing,
sequence mapping, spatial clustering, Fpocket parsing, pocket matching, or UI
workflow orchestration.
