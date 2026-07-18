# Paper Relevance

The paper relevance stage determines whether a cleaned `StructuredArticle`
contains target-level evidence suitable for later binding-pocket extraction.
It does not extract pocket residues, perform residue-level target attribution,
call GROBID, inspect structures, run Fpocket, or use bound ligands.

## Inputs

- requested target name;
- optional gene symbol;
- optional UniProt accession;
- cleaned `StructuredArticle` from the GROBID pipeline;
- injected provider-independent `LLMClient`;
- `LLMSettings` for JSON mode and article character limits.

## Decision Contract

The classifier asks whether the article:

1. concerns the requested protein or a clearly identified construct;
2. describes a small-molecule binding site;
3. contains residue-level evidence for that site.

The output is strict JSON validated as `PaperRelevance`.

Positive relevance decisions require at least one supporting `EvidenceSpan`.
Missing evidence remains missing. Ranking scores are not produced here.

## Exclusions

The prompt instructs the model to mark articles irrelevant when they contain:

- unrelated proteins;
- comparison proteins only;
- PPI-only regions;
- DNA- or RNA-binding regions;
- expression tags;
- crystallographic notation;
- generic catalytic descriptions without small-molecule binding context;
- purely computational docking claims without residue-level evidence;
- target mentions without a binding-pocket description.

## Schema Repair

If the first model response is malformed or fails validation, the classifier
keeps that invalid response in memory and performs one schema-repair retry. The
invalid response is not persisted by default.

## Privacy And Logging

The relevance classifier does not log full article text, prompts, or model
responses. Prompts and responses are not saved to disk by default.

## Limitations

This stage is paper-level screening only. It does not decide which residues are
valid, which target each residue belongs to, or which geometric pocket should be
selected. Those decisions belong to later extraction, refinement, mapping, and
matching modules.
