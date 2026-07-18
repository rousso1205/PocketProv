# Pocket Extraction

The initial literature extraction stage converts a relevant cleaned
`StructuredArticle` into a raw `LiteratureExtractionResult`. It uses an injected
provider-independent `LLMClient` and validates the returned JSON with the locked
Pydantic schemas.

## Inputs

- requested target identity;
- cleaned `StructuredArticle`;
- validated `PaperRelevance`;
- injected `LLMClient`;
- `LLMSettings`.

If `PaperRelevance.is_relevant` is false, the stage returns an empty extraction
without calling the LLM.

## Output Contract

The output is strict `LiteratureExtractionResult` JSON:

- `article_id`;
- the original validated `PaperRelevance`;
- zero or more `ExtractedLiteraturePocket` records;
- zero or more `RejectedResidueMention` records.

The locked `ExtractedLiteraturePocket` schema does not yet have separate fields
for pocket type or ligand names. Until a future schema version adds those
fields, explicitly stated pocket type and ligand names are preserved in the
pocket `description` and supporting evidence text.

## Scientific Rules

The stage extracts only explicit statements from the cleaned article. It must
not infer known motifs, missing residues, chain IDs, or target attribution. It
must not merge pockets, use PDB coordinates, inspect Fpocket output, or perform
structural analysis.

Comparison-protein mentions are preserved for later refinement and
clause-level target attribution. Ligand atom notation is preserved as text but
must not be converted into protein residues.

The prompt excludes His-tags, P21, C-3, C-4', N-1, references, and figure
numbers from protein-residue extraction. Rejected residue-like mentions require
a reason and evidence.

## Validation

Accepted residue mentions require exact evidence spans. Chain IDs may remain
null when not explicitly stated. Standard amino-acid names must be valid
three-letter codes; malformed names must be rejected or marked non-standard
with an explicit label.

Malformed or schema-invalid provider output gets one schema-repair retry. The
first invalid response is kept only in memory for diagnostics and is not
persisted by default.

## Limitations

This is not refinement. It does not perform clause-level target attribution,
PDB mapping, spatial clustering, Fpocket matching, pocket merging, or Streamlit
orchestration.
