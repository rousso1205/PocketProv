# Project Specification: Literature-Driven Binding Pocket Platform

## 1. Problem Statement

Researchers often need to identify the biologically relevant small-molecule binding pocket for a protein structure before docking, virtual screening, or mechanistic analysis. Geometry-based pocket predictors such as Fpocket can produce many plausible cavities, but they do not know which pockets are supported by experimental literature. Scientific papers may describe binding-site residues, but these descriptions are difficult to extract, normalize, map to a structure, and convert into a usable 3D pocket volume.

This project will build a local, auditable, open-source platform that combines literature-derived residue evidence with Fpocket-generated geometric candidates. The LLM component extracts and refines textual evidence; it does not directly predict 3D cavities. Fpocket provides the production geometric pocket representation.

## 2. Intended Users

- Computational chemists preparing docking boxes or pocket grids.
- Structural biologists reviewing ligand-binding evidence.
- Drug discovery scientists triaging known binding sites.
- Bioinformatics developers building reproducible pocket-selection workflows.
- Scientific reviewers who need an audit trail for automated residue and pocket decisions.

## 3. Supported Use Case For Version 1

Version 1 supports a single local analysis job:

Input:

- target protein name
- optional gene symbol
- optional UniProt ID
- one PDB or mmCIF structure
- one or more PDF papers

Output:

- relevance result for each paper
- accepted and rejected residue mentions with evidence
- literature-defined pockets
- sequence and chain mappings
- spatial residue clusters
- Fpocket candidates with real descriptors
- selected or merged pockets
- final grid representation
- interactive visualization
- JSON, CSV, PDB/PQR, and grid exports

## 4. Explicit Non-Goals

- The LLM must not directly predict 3D cavities.
- Fixed-radius residue spheres are not production pocket geometry.
- Ligand-distance contacts must not drive literature-based ranking unless the user explicitly chooses validation mode.
- Ranking scores must not be presented as biological probabilities.
- The system will not silently choose one chain when mappings are ambiguous.
- Version 1 will not attempt full autonomous scientific interpretation without human review.
- Version 1 will not guarantee exact reproduction of the reference paper’s private/custom scripts or supplementary thresholds unless those parameters are available.
- Version 1 will not replace expert review for publication, regulatory, or high-value drug discovery decisions.

## 5. Input Contracts

Required inputs:

- `target_name`: human-readable target protein name.
- `structure_file`: one `.pdb`, `.cif`, or `.mmcif` file.
- `papers`: one or more `.pdf` files.

Optional inputs:

- `gene_symbol`: target gene symbol.
- `uniprot_id`: UniProt accession.
- `target_aliases`: user-provided names/synonyms.
- `selected_chains`: user-provided chain restrictions.
- `fpocket_config`: Fpocket executable path and parameters.
- `validation_ligand_ids`: ligand residue names for retrospective validation only.

Contract rules:

- Structures must be parseable into chains, residues, atoms, and coordinates.
- PDFs must be convertible by GROBID into structured text.
- The requested target identity must be available to the literature extraction step.
- Missing chain IDs in literature must remain unresolved until structural mapping.

## 6. Output Contracts

Primary outputs:

- `analysis_report.json`: complete auditable report.
- `paper_relevance.csv`: paper-level relevance decisions.
- `residue_mentions.csv`: accepted and rejected residue mentions.
- `mapping_table.csv`: residue-to-structure mapping table.
- `fpocket_candidates.csv`: parsed Fpocket descriptors.
- `selected_pockets.csv`: selected and merged candidates.
- `selected_pocket_atoms.pdb` or `.pqr`: selected pocket atom representation.
- `final_grid`: grid points generated from selected Fpocket alpha spheres.
- interactive visualization bundle or local viewer state.

Output rules:

- Every accepted residue requires a supporting text span.
- Every rejected residue requires a rejection reason.
- Every residue must distinguish source notation from mapped structure residue.
- Missing values must remain missing; missing Fpocket scores must not receive positive defaults.
- Predicted, literature-supported, and experimentally validated information must be labeled separately.

## 7. Complete Processing Pipeline

1. Parse user inputs and create an analysis job.
2. Parse PDB/mmCIF structure into chains, residues, atoms, ligands, and sequences.
3. Convert PDFs to structured text using GROBID.
4. Assess each paper for relevance to the requested target and residue-level small-molecule binding-site evidence.
5. Extract literature-defined binding pockets and residue mentions.
6. Refine extraction to reject artifacts, comparison-protein residues, expression tags, crystallographic notation, ligand atom labels, unrelated functional sites, and non-small-molecule sites.
7. Attribute each residue-containing clause to the requested target or another protein.
8. Preserve accepted and rejected residue mentions with evidence and reasons.
9. Map accepted literature residues to compatible PDB/mmCIF residues using sequence correspondence.
10. Preserve all equivalent-chain mappings initially.
11. Mark ambiguous mappings for review rather than silently selecting one.
12. Resolve spatial residue clusters only after residue-to-chain mapping.
13. Run Fpocket and parse real pocket atoms, alpha spheres, score, druggability, volume, and other descriptors.
14. Match literature-defined residue sets to Fpocket candidate residue sets.
15. Evaluate fragmented Fpocket candidates for merging when spatially adjacent and supported by the same literature-defined pocket.
16. Keep ligand-coordinate validation separate from literature-based ranking.
17. Build selected pocket geometry from Fpocket alpha spheres.
18. Convert selected alpha spheres into a 1.5 angstrom grid.
19. Apply convex-hull filtering using pocket heavy atoms.
20. Apply protein-clash filtering using protein atom radii.
21. Generate visualization of structure, evidence residues, Fpocket candidates, selected alpha spheres, final grid, and validation ligand if requested.
22. Export JSON, CSV, PDB/PQR, and grid artifacts.

## 8. Component Responsibilities

`ingest`

- Validate file types and job configuration.
- Track input provenance.

`structure`

- Parse PDB/mmCIF.
- Extract chains, residues, atoms, coordinates, sequences, ligands, and assemblies.

`grobid`

- Convert PDFs to structured text.
- Preserve sections, captions, tables when available.

`literature`

- Classify paper relevance.
- Extract target-specific small-molecule binding-site descriptions.
- Produce literature-defined pocket records.

`residue_validation`

- Normalize residue notation.
- Reject artifacts and comparison-protein residues.
- Attribute residue clauses to targets.

`mapping`

- Align target/literature residues to structure sequences.
- Preserve equivalent-chain mappings.
- Detect ambiguous and unmatched residues.

`spatial_resolution`

- Cluster mapped residues after chain mapping.
- Resolve equivalent sites and interface pockets with explicit ambiguity tracking.

`fpocket`

- Run Fpocket.
- Parse real pocket atoms, alpha spheres, descriptors, scores, druggability, and volume.

`matching`

- Match literature-defined pockets to Fpocket candidates.
- Calculate recall, precision, Jaccard similarity, distances, and ranking score.

`merging`

- Merge fragmented Fpocket candidates only when justified by spatial adjacency and literature-defined pocket identity.

`grid`

- Convert selected alpha spheres to 1.5 angstrom grid.
- Apply convex-hull and clash filtering.

`visualization`

- Show protein, accepted residues, rejected/ambiguous states, candidates, alpha spheres, grid, and optional validation ligand.

`reporting`

- Export complete machine-readable and human-reviewable artifacts.

## 9. Scientific Terminology

- **Geometric candidate**: a candidate pocket generated by Fpocket from structure geometry.
- **Literature-defined pocket**: a binding site described in text with residue-level evidence.
- **Accepted residue mention**: residue mention attributed to the requested target and supported by binding-site context.
- **Rejected residue mention**: residue-like text rejected with an explicit reason.
- **Mapped residue**: accepted literature residue matched to one or more structure residues.
- **Equivalent chains**: chains with sufficient sequence correspondence to represent the same protein copy.
- **Interface pocket**: pocket formed by residues from more than one chain.
- **Alpha sphere**: Fpocket sphere representing local cavity geometry.
- **Final grid**: filtered volumetric representation derived from selected Fpocket alpha spheres.
- **Validation ligand**: crystallized ligand used for retrospective validation, not default ranking.

## 10. Data Models

Core records:

- `JobConfig`
- `TargetIdentity`
- `ParsedStructure`
- `PaperText`
- `PaperRelevanceResult`
- `ResidueMention`
- `RejectedResidueMention`
- `LiteraturePocket`
- `SequenceMapping`
- `ResidueMappingRecord`
- `SpatialResidueCluster`
- `FpocketCandidate`
- `FpocketAlphaSphere`
- `PocketMatch`
- `MergedPocketCandidate`
- `GridPoint`
- `ValidationResult`
- `AuditReport`

Required residue mention fields:

- source notation
- normalized residue name
- residue number
- optional source chain ID
- source paper
- source section
- supporting text span
- attributed target
- acceptance status
- rejection reason if rejected

Required mapping fields:

- source notation
- supporting evidence
- mapped chain candidates
- selected chain, if unambiguous
- mapped residue name and number
- mapping method
- mapping confidence
- ambiguity
- unmatched reason

Required Fpocket fields:

- pocket ID
- pocket atom file
- alpha spheres
- complete pocket residue set
- score
- druggability score
- volume
- alpha-sphere count
- parsed source files

## 11. Configurable Thresholds

Thresholds must be explicit in the report:

- paper relevance threshold
- target attribution confidence threshold
- residue extraction confidence threshold
- sequence similarity threshold for chain correspondence
- spatial clustering parameters
- cluster-to-literature pocket match threshold
- residue-contact threshold for Fpocket pocket membership
- minimum Jaccard threshold for candidate matching
- spatial adjacency threshold for fragmented-pocket merging
- grid spacing, default `1.5 angstrom`
- convex-hull inclusion tolerance
- protein-clash distance or van der Waals radius policy

Inferred design decision: defaults should be conservative and configurable, with no hidden positive defaults for missing scientific descriptors.

## 12. Error-Handling Principles

- Fail closed on unsupported structure or PDF formats.
- Preserve partial results where scientifically meaningful.
- Mark ambiguous mappings rather than selecting silently.
- Keep missing Fpocket descriptors as null/missing.
- Report failed GROBID conversion per paper.
- Report failed Fpocket execution with command, exit status, and stderr.
- Do not treat LLM formatting failure as scientific absence.
- Do not merge pockets when evidence is insufficient.
- Do not discard rejected residue mentions; export them with reasons.

## 13. Auditability Requirements

Every report must include:

- input file names and hashes
- software versions
- model name and prompt version, if LLM is used
- Fpocket command and parameters
- all configurable thresholds
- paper relevance decisions
- accepted residue mentions with text spans
- rejected residue mentions with reasons
- sequence and chain mapping decisions
- ambiguity records
- Fpocket candidate descriptors
- pocket matching metrics
- merge decisions and justifications
- final grid generation parameters
- distinction between prediction, literature support, and experimental validation

## 14. Human-Review Checkpoints

Human review is required or strongly recommended when:

- target attribution is low confidence
- residue evidence appears only in tables or figures
- accepted residues map to multiple equivalent chains
- an interface pocket is inferred
- Fpocket splits one likely pocket into multiple candidates
- Fpocket merges adjacent known sites into one candidate
- literature sources disagree
- comparison proteins are discussed near target residues
- validation ligand suggests a different site than literature evidence
- final selected pocket has low recall, precision, or Jaccard similarity

## 15. Validation And Benchmark Strategy

Testing levels:

- unit tests for residue normalization and rejection
- unit tests for clause-level target attribution
- fixture tests for GROBID section parsing
- fixture tests for sequence mapping and chain ambiguity
- fixture tests for Fpocket parser output
- deterministic pocket matching and merging tests
- grid generation tests with known alpha spheres
- end-to-end tests using curated benchmark examples

Benchmark metrics:

- paper relevance accuracy
- pocket number accuracy
- pocket recall
- pocket false positive rate
- residue-level precision
- residue-level recall
- residue-level F1
- mapping accuracy
- candidate matching Jaccard similarity
- merged-pocket correctness
- final grid sanity checks

Benchmark datasets should include:

- negative-control papers
- single-pocket papers
- multi-pocket papers
- homomers
- heteromers
- interface pockets
- comparison-protein discussions
- structures with numbering differences
- structures with and without crystallized ligands

## 16. Security And Privacy Requirements

- The platform must run locally by default.
- User structures and PDFs must not be uploaded unless the user explicitly configures an external service.
- API keys must be read from environment variables or local config, not stored in reports.
- Reports must not include secrets.
- Temporary files should be stored in job-specific directories.
- External LLM use must be optional and clearly disclosed.
- The system should support offline/manual extraction modes for private projects.

## 17. Definition Of MVP Completion

The MVP is complete when it can locally process one target, one structure, and one or more PDFs to produce:

- GROBID-derived structured text
- paper relevance result
- accepted and rejected residue mentions with evidence
- literature-defined pockets
- sequence/chain mapping table with ambiguity handling
- Fpocket candidates parsed from real Fpocket output
- literature-to-Fpocket matching metrics
- selected and optionally merged pocket candidates
- final grid from real Fpocket alpha spheres
- interactive visualization
- JSON and CSV exports
- deterministic tests for the core scientific failure modes

MVP acceptance requires that chain ambiguity is explicit, ligand validation is separate, and no fixed-radius fallback is presented as production geometry.

## 18. Definition Of Publication-Ready Completion

Publication-ready completion requires:

- robust benchmark evaluation across diverse protein classes
- documented prompts and prompt versions
- reproducible GROBID, Fpocket, mapping, matching, and grid parameters
- validated sequence correspondence across numbering discrepancies
- strong handling of homomers, heteromers, and interface pockets
- real Fpocket alpha-sphere based grid generation
- convex-hull and clash-filter verification
- documented limitations and human-review requirements
- comparison against manually curated ground truth
- stable report schema
- packaged local installation workflow
- open-source documentation sufficient for independent reproduction

Publication-ready status does not require perfect automation. It requires transparent, reproducible, scientifically defensible automation with explicit uncertainty and review points.
