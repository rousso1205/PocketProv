# Architecture

This document describes the platform architecture defined by `docs/PROJECT_SPECIFICATION.md`.

The platform is an auditable, literature-guided binding-pocket prioritization system. The LLM extracts and refines literature evidence; it does not predict 3D cavities. Fpocket generates geometric candidates from protein structure. Literature residues are mapped to structure chains before spatial resolution, then used to filter, prioritize, and audit Fpocket candidates.

Downstream modules may not invent information missing from upstream modules. Missing scientific values must remain missing, usually represented as `null` in reports. Ranking scores are scores, not biological probabilities.

## Data-Flow Diagram

```mermaid
flowchart TD
    A["Job inputs: target, structure, PDFs"] --> B["Job and input management"]
    B --> C["Scientific PDF parsing"]
    B --> F["Protein structure parsing"]
    C --> D["Literature relevance classification"]
    D --> E["Residue and pocket extraction"]
    E --> G["Extraction refinement and target attribution"]
    F --> H["Sequence and chain mapping"]
    G --> H
    H --> I["Spatial clustering and interface detection"]
    F --> J["Fpocket execution and parsing"]
    I --> K["Literature-to-geometry matching"]
    J --> K
    K --> L["Pocket merging"]
    L --> M["Grid construction and refinement"]
    M --> N["Ranking and reporting"]
    F --> O["Retrospective ligand validation"]
    O --> N
    N --> P["Visualization and export"]
    Q["Streamlit orchestration"] --> B
    Q --> P
```

## Key Object Distinctions

- **Literature pocket**: A binding site described in paper text, containing accepted residue mentions and supporting evidence spans. It has no inherent 3D cavity geometry.
- **Mapped literature pocket**: A literature pocket after residue-to-structure mapping. It may map to one chain, multiple equivalent chains, an interface cluster, or remain ambiguous.
- **Geometric Fpocket candidate**: A real Fpocket candidate parsed from Fpocket output files, including pocket atoms, alpha spheres, scores, druggability, volume, and complete residue set.
- **Merged geometric pocket**: One or more Fpocket candidates merged because evidence indicates they represent one functional site.
- **Final grid pocket**: The volumetric grid generated from selected Fpocket alpha spheres, then refined by convex-hull and protein-clash filtering.
- **Retrospective ligand validation result**: Optional validation against crystallized ligand coordinates. This is separate from production literature-based ranking unless the user explicitly chooses validation mode.

## 1. Job And Input Management

Responsibility:

- Create a local analysis job.
- Validate required inputs and job configuration.
- Record input provenance.

Inputs:

- target protein name
- optional gene symbol, UniProt ID, aliases
- one PDB/mmCIF structure
- one or more PDFs
- optional Fpocket configuration

Outputs:

- `JobConfig`
- normalized file references
- input hashes and provenance

Pydantic models:

- `JobConfig`
- `TargetIdentity`
- `InputFile`
- `AnalysisJob`

Dependencies:

- Python standard library
- `pathlib`
- Pydantic

Errors:

- missing target
- unsupported file type
- unreadable file
- duplicate or conflicting inputs

Tests:

- accepts valid jobs
- rejects missing structure
- rejects unsupported paper format
- records stable input hashes

Determinism:

- Deterministic.

## 2. Scientific PDF Parsing

Responsibility:

- Convert PDFs into structured scientific text.
- Preserve sections, captions, and document metadata where possible.

Inputs:

- PDF files
- job target metadata

Outputs:

- `PaperText`
- structured sections
- conversion diagnostics

Pydantic models:

- `PaperText`
- `PaperSection`
- `GrobidParseResult`

Dependencies:

- GROBID
- Docker Compose for GROBID service
- optional local text cleanup utilities

Errors:

- GROBID unavailable
- PDF unreadable
- empty extracted text
- malformed GROBID response

Tests:

- fixture PDF converts to expected sections
- captions are preserved
- references/methods can be identified
- failed conversion is reported per paper

Determinism:

- Deterministic after GROBID version and configuration are fixed.

## 3. Literature Relevance Classification

Responsibility:

- Decide whether each paper is relevant to the requested target and contains residue-level small-molecule binding-site descriptions.

Inputs:

- `PaperText`
- `TargetIdentity`

Outputs:

- `PaperRelevanceResult`

Pydantic models:

- `PaperRelevanceResult`
- `RelevanceEvidence`

Dependencies:

- LLM provider or offline/manual rule mode

Errors:

- LLM unavailable
- malformed model output
- target not mentioned
- no residue-level evidence

Tests:

- relevant positive-control papers
- negative-control papers
- comparison-protein papers
- malformed LLM response fixtures

Determinism:

- LLM-dependent unless using a fixed offline fixture or manual mode.

## 4. Residue And Pocket Extraction

Responsibility:

- Extract literature-defined small-molecule binding pockets and residue mentions from relevant papers.
- Preserve source text spans for every accepted candidate before refinement.

Inputs:

- `PaperText`
- `PaperRelevanceResult`
- `TargetIdentity`

Outputs:

- preliminary `LiteraturePocket`
- preliminary `ResidueMention`

Pydantic models:

- `LiteraturePocket`
- `ResidueMention`
- `ExtractionResult`

Dependencies:

- LLM provider
- residue normalization utilities

Errors:

- malformed extraction JSON
- unsupported residue notation
- missing required evidence span

Tests:

- single-pocket paper extraction
- multi-pocket paper extraction
- no-pocket paper produces no pockets
- residue evidence span required

Determinism:

- LLM-dependent.

## 5. Extraction Refinement And Target Attribution

Responsibility:

- Refine extracted residues and pockets.
- Attribute residue-containing clauses to the requested target.
- Reject artifacts and comparison-protein residues with explicit reasons.

Inputs:

- preliminary `LiteraturePocket`
- preliminary `ResidueMention`
- `PaperText`
- `TargetIdentity`

Outputs:

- accepted residue mentions
- rejected residue mentions
- refined literature pockets

Pydantic models:

- `AcceptedResidueMention`
- `RejectedResidueMention`
- `RefinedLiteraturePocket`
- `RejectionReason`

Dependencies:

- LLM provider for refinement
- deterministic validators for residue notation and artifact detection

Errors:

- target attribution below threshold
- comparison-protein attribution
- missing evidence span
- artifact residue notation

Tests:

- rejects His-tags
- rejects space groups
- rejects ligand atom positions
- rejects citations and figure labels
- rejects comparison-protein residues such as DAPK1 residues in a GSK3B job

Determinism:

- Mixed. Clause-level target attribution may be LLM-dependent, but artifact validators should be deterministic.

## 6. Protein Structure Parsing

Responsibility:

- Parse protein structure into chains, residues, atoms, ligands, coordinates, and sequences.

Inputs:

- PDB/mmCIF structure file

Outputs:

- `ParsedStructure`
- chain sequences
- residue records
- atom records
- ligand records

Pydantic models:

- `ParsedStructure`
- `StructureChain`
- `StructureResidue`
- `StructureAtom`
- `LigandRecord`

Dependencies:

- Biopython
- Gemmi

Errors:

- invalid structure file
- missing coordinates
- unsupported residue records
- inconsistent chain IDs

Tests:

- parses PDB fixtures
- parses mmCIF fixtures
- preserves chain IDs
- preserves insertion codes
- distinguishes protein atoms from ligands

Determinism:

- Deterministic.

## 7. Sequence And Chain Mapping

Responsibility:

- Map accepted literature residues to compatible structure chains using sequence correspondence.
- Preserve all equivalent-chain mappings initially.
- Mark ambiguity explicitly.

Inputs:

- accepted residue mentions
- refined literature pockets
- `ParsedStructure`
- optional UniProt ID

Outputs:

- `SequenceMapping`
- `ResidueMappingRecord`
- mapped literature pockets
- ambiguity records

Pydantic models:

- `SequenceMapping`
- `ResidueMappingRecord`
- `MappedLiteraturePocket`
- `MappingAmbiguity`

Dependencies:

- Biopython alignment
- optional Gemmi sequence utilities

Errors:

- no compatible chain
- residue absent from structure
- residue name mismatch
- multiple compatible chains
- low sequence identity

Tests:

- exact numbering match
- insertion/deletion mapping
- residue name mismatch
- equivalent homomer chains preserved
- ambiguity not silently resolved

Determinism:

- Deterministic.

## 8. Spatial Clustering And Interface Detection

Responsibility:

- Perform spatial resolution only after residue-to-chain mapping.
- Detect equivalent pockets and interface pockets.

Inputs:

- mapped literature pockets
- residue coordinates
- chain mapping records

Outputs:

- `SpatialResidueCluster`
- interface pocket candidates
- unresolved ambiguity records

Pydantic models:

- `SpatialResidueCluster`
- `InterfacePocketCandidate`
- `SpatialResolutionResult`

Dependencies:

- NumPy
- SciPy
- scikit-learn MeanShift

Errors:

- insufficient mapped residues
- unresolved chain ambiguity
- cluster overlap ambiguity
- parameters not configured

Tests:

- single-chain cluster
- equivalent homomer clusters
- chain-crossing interface pocket
- closely adjacent distinct sites remain distinct when evidence differs

Determinism:

- Deterministic when clustering parameters are fixed.

## 9. Fpocket Execution And Parsing

Responsibility:

- Run Fpocket as an external command.
- Parse actual Fpocket output files, pocket atoms, alpha spheres, and descriptors.

Inputs:

- structure file
- Fpocket configuration

Outputs:

- `FpocketRunResult`
- `FpocketCandidate`
- `FpocketAlphaSphere`

Pydantic models:

- `FpocketConfig`
- `FpocketRunResult`
- `FpocketCandidate`
- `FpocketAlphaSphere`

Dependencies:

- Fpocket executable
- subprocess without `shell=True`
- pathlib

Errors:

- executable missing
- non-zero exit code
- missing output files
- parse failure
- missing descriptor values

Tests:

- wrapper reports failed command
- parser reads fixture pocket atom files
- parser reads fixture alpha spheres
- missing scores remain null

Determinism:

- Deterministic when Fpocket version and parameters are fixed.

## 10. Literature-To-Geometry Matching

Responsibility:

- Match mapped literature pockets to Fpocket geometric candidates.
- Calculate recall, precision, Jaccard similarity, and residue-to-pocket distances.

Inputs:

- mapped literature pockets
- spatial residue clusters
- Fpocket candidates

Outputs:

- `PocketMatch`
- match metrics
- candidate ranking inputs

Pydantic models:

- `PocketMatch`
- `PocketMatchMetrics`

Dependencies:

- NumPy
- SciPy

Errors:

- no Fpocket candidates
- no mapped literature residues
- candidate has missing residue set
- denominator ambiguity

Tests:

- cleaned denominator calculations
- Jaccard calculations
- no positive default for missing scores
- ambiguous mappings excluded or flagged according to policy

Determinism:

- Deterministic.

## 11. Pocket Merging

Responsibility:

- Merge fragmented Fpocket candidates only when justified.
- Preserve component provenance.

Inputs:

- `PocketMatch`
- Fpocket candidates
- mapped literature pockets
- optional validation ligand result

Outputs:

- `MergedGeometricPocket`
- merge decisions
- merge rejection reasons

Pydantic models:

- `MergedGeometricPocket`
- `PocketMergeDecision`

Dependencies:

- NumPy
- SciPy

Errors:

- insufficient spatial adjacency
- distinct literature pockets
- no shared evidence
- ligand-only support in production ranking mode

Tests:

- fragmented kinase pocket merging
- adjacent distinct sites not merged
- ligand-bridged validation kept separate
- component IDs preserved

Determinism:

- Deterministic.

## 12. Grid Construction And Refinement

Responsibility:

- Convert selected Fpocket alpha spheres into a 1.5 angstrom grid.
- Apply convex-hull and protein-clash filtering.

Inputs:

- selected or merged geometric pocket
- Fpocket alpha spheres
- pocket heavy atoms
- protein atoms
- grid configuration

Outputs:

- `FinalGridPocket`
- grid points
- grid metadata

Pydantic models:

- `GridConfig`
- `GridPoint`
- `FinalGridPocket`
- `GridRefinementResult`

Dependencies:

- NumPy
- SciPy spatial geometry

Errors:

- no alpha spheres
- no pocket atoms
- convex hull failure
- all grid points filtered out

Tests:

- grid spacing is 1.5 angstrom by default
- points inside alpha spheres retained
- points outside convex hull removed
- protein-clashing points removed

Determinism:

- Deterministic.

## 13. Ranking And Reporting

Responsibility:

- Rank candidates using explicit, configurable scores.
- Export full audit report.
- Distinguish predicted, literature-supported, and experimentally validated information.

Inputs:

- paper relevance results
- refined residue mentions
- mapping records
- Fpocket candidates
- match metrics
- merge decisions
- final grid
- optional validation results

Outputs:

- `AuditReport`
- JSON report
- CSV tables
- selected pocket summary

Pydantic models:

- `RankingConfig`
- `PocketRankingScore`
- `AuditReport`
- `ExportManifest`

Dependencies:

- Pydantic
- pandas or CSV standard library

Errors:

- missing required audit fields
- inconsistent candidate IDs
- invalid score denominator
- attempt to report missing values as inferred values

Tests:

- complete report schema
- missing values remain null
- ranking score labeled as score, not probability
- ligand validation separated from ranking

Determinism:

- Deterministic after upstream LLM outputs are fixed.

## 14. Visualization And Export

Responsibility:

- Provide interactive visualization and export artifacts.
- Show evidence residues, Fpocket candidates, alpha spheres, final grid, and optional validation ligand.

Inputs:

- parsed structure
- accepted and rejected residue mentions
- mapped literature pockets
- Fpocket candidates
- selected/merged pockets
- final grid
- report metadata

Outputs:

- interactive viewer
- JSON export
- CSV export
- PDB/PQR export
- grid export

Pydantic models:

- `VisualizationState`
- `ExportManifest`

Dependencies:

- py3Dmol for MVP visualization
- file exporters

Errors:

- missing coordinates
- missing selected pocket
- unsupported export format
- visualization asset load failure

Tests:

- exported files exist
- selected residues and grid are represented
- optional validation ligand visually separated
- export manifest matches files

Determinism:

- Deterministic, except visual rendering may depend on browser/runtime.

## 15. Streamlit Orchestration

Responsibility:

- Provide the initial user interface.
- Collect inputs.
- Trigger pipeline execution.
- Display results and review checkpoints.

Inputs:

- user-uploaded structure
- user-uploaded PDFs
- target metadata
- configuration choices

Outputs:

- UI state
- pipeline job execution
- displayed tables and visualization
- downloadable artifacts

Pydantic models:

- `JobConfig`
- `AnalysisJob`
- `AuditReport`
- `VisualizationState`

Dependencies:

- Streamlit
- py3Dmol component rendering
- service-layer modules

Errors:

- invalid user input
- failed job step
- missing external service
- export failure

Tests:

- service modules tested independently
- smoke test for job construction
- UI does not contain scientific logic
- UI displays human-review checkpoints

Determinism:

- Orchestration is deterministic for fixed user inputs and fixed upstream model outputs. LLM-dependent steps remain LLM-dependent.

## Information Provenance Rule

Each module may transform, validate, map, or reject upstream information, but it may not invent scientific facts that were absent upstream.

Examples:

- A missing Fpocket score remains `null`.
- A missing chain ID remains unresolved until mapping.
- An ambiguous chain mapping remains ambiguous until an explicit resolution step or human review.
- A ligand contact may be reported as validation evidence, but not as literature evidence.
- A fixed-radius fallback may be used only for debugging or visualization prototypes, not as production Fpocket geometry.
