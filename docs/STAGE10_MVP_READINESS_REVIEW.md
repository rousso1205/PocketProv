# Stage 10 MVP Readiness Review

This review summarizes the current local MVP readiness of the
literature-guided binding-pocket platform. It uses the implemented pipeline,
the frozen three-target benchmark, Stage 9h policy benchmark results, Stage 9i
post-hoc validation, and Stage 9j interpretation.

No production code, schemas, thresholds, tests, or benchmark outputs are changed
by this document.

## 1. Implemented Platform Capabilities

The repository now contains a working local research-software pipeline for
literature-guided pocket prioritization.

Implemented capabilities include:

- job and input management with artifact manifests;
- PDF parsing through GROBID;
- structured article cleaning;
- local replaceable LLM client abstraction, including Ollama and fake clients;
- paper relevance classification;
- literature pocket and residue extraction;
- deterministic residue filtering;
- clause-level target attribution;
- literature refinement with explicit validation and fallback policy support;
- PDB/mmCIF structure parsing;
- sequence-aware chain mapping;
- spatial clustering and interface resolution;
- native and Docker-backed Fpocket execution;
- real Fpocket output parsing, including descriptors, pocket atoms, and alpha
  spheres;
- literature-residue to Fpocket-candidate matching;
- fragmented pocket merging;
- Fpocket descriptor normalization;
- explainable baseline ranking;
- selected-pocket grid generation and export;
- baseline end-to-end orchestration;
- frozen-output policy benchmarking;
- post-hoc ligand and known-pocket validation.

The platform preserves the central scientific architecture: the LLM extracts
and audits literature evidence, while Fpocket supplies the geometric pocket
candidates. The LLM does not directly predict 3D cavities.

## 2. Validated Three-Target Evidence

The frozen three-target benchmark includes:

- GSK3B / 6AE3, kinase;
- DHODH / 6OC0, enzyme;
- ADRB2 / 3SN6, GPCR.

All three targets completed Stage 8 with technical success. None passed the
current strict scientific validation gate because strict literature match
acceptance remained blocked by `matching_pocket_missing`.

| Target | Fpocket candidates | Rankable geometric matches | Selected result | Final grid | Stage 8 technical success | Stage 8 scientific pass |
|---|---:|---:|---|---:|---:|---:|
| GSK3B / 6AE3 | 83 | 21 | pocket1 | 498 points | yes | no |
| DHODH / 6OC0 | 19 | 4 | pocket2 | 366 points | yes | no |
| ADRB2 / 3SN6 | 106 | 22 | pocket1 | 261 points | yes | no |

Stage 9h compared policy behavior over 208 normalized candidates:

- baseline eligible candidates: 0;
- recall-driven eligible candidates: 5;
- MMEF eligible candidates: 0;
- strict accepted candidates under all policies: 0.

Stage 9i retrospective validation found ligand validation data for all three
targets:

| Target | Ligand box coverage | Ligand grid coverage | Alpha-sphere coverage | Known-site residue recall |
|---|---:|---:|---:|---|
| GSK3B / 6AE3 | 0.500 | 0.500 | 0.500 | 1.000 |
| DHODH / 6OC0 | 0.421 | 0.382 | 0.447 | not supplied |
| ADRB2 / 3SN6 | 0.889 | 0.852 | 0.778 | not supplied |

These results support a diagnostic conclusion: selected pockets can overlap
retrospective ligand geometry even when strict literature-overlap admission
fails. They do not justify changing production policy defaults yet.

## 3. Production-Ready Components

The following components are ready to expose in a local MVP, with appropriate
warnings:

- input registration and artifact manifests;
- GROBID PDF parsing and article cleaning;
- local Ollama-compatible structured-output client;
- deterministic residue filtering and target attribution audit records;
- structure parsing;
- sequence mapping with ambiguity preservation;
- Fpocket execution and parsing;
- descriptor normalization;
- grid generation from selected Fpocket alpha spheres;
- JSON/Markdown/CSV-style audit output generation;
- post-hoc validation as a separate evaluation layer.

These components have deterministic tests and are organized in the canonical
`pocket_platform` package.

## 4. Diagnostic-Only Components

The following pieces should remain diagnostic in the MVP:

- strict Stage 8 scientific pass/fail status;
- Stage 2 deterministic fallback policy;
- Stage 9h policy comparison outputs;
- MMEF policy evaluation;
- retrospective ligand and known-pocket validation;
- three-target benchmark interpretation;
- any policy conclusion based on the current three-target pilot.

Diagnostic-only means the result can be shown to users as audit context, but it
must not be presented as a validated biological conclusion.

## 5. Known Scientific Limitations

Important limitations:

- strict literature-match acceptance is currently brittle for sparse literature
  residue evidence;
- the current MMEF configuration admitted no candidates in the three-target
  pilot;
- Stage 8 refinement fallback was invoked for all three benchmark targets;
- frozen Stage 8 normalized evidence may use placeholder literature pocket IDs;
- only GSK3B has configured known-site residue labels;
- DHODH and ADRB2 validation are ligand-only in the current benchmark;
- ligand coverage metrics are retrospective and cannot validate production
  ranking causality;
- LLM quality remains model- and prompt-dependent;
- human review remains required for scientific interpretation;
- the MVP is not a docking engine and does not perform virtual screening.

## 6. Required User-Facing Warnings

The MVP must display or include these warnings in reports:

- ranking scores are scores, not probabilities;
- bound ligands are used only for retrospective validation unless the user
  explicitly runs validation mode;
- literature residues are extracted from text and require human review;
- comparison-protein residues are rejected only when attribution evidence is
  available;
- chain ambiguity is preserved and should be reviewed;
- missing values mean unavailable, not zero;
- strict scientific validation can fail even when a rankable geometric pocket
  exists;
- MMEF is benchmark-only and not the production default;
- generated grids are derived from selected Fpocket alpha spheres, not from
  docking or ligand fitting;
- the platform is research software under development.

## 7. Post-hoc-Only Information

The following must remain post-hoc only:

- crystallized ligand coordinates;
- known ligand residue names;
- known-site residue labels supplied for benchmark validation;
- ligand box coverage;
- ligand grid coverage;
- alpha-sphere ligand coverage;
- top-1 and top-3 known-pocket recovery metrics.

These data can be shown after production outputs are frozen, but they must not
influence literature matching, candidate ranking, grid generation, or policy
admission.

## 8. MVP Run Modes

Recommended MVP run modes:

1. **Production Local Analysis**

   User supplies target identity, structure, and PDF papers. The platform runs
   the literature-to-Fpocket workflow and produces an auditable ranked pocket
   and grid.

2. **Diagnostic Validation Run**

   User runs a known benchmark target and receives Stage 8-style technical and
   scientific diagnostics, including strict acceptance failures and rankable
   geometric candidates.

3. **Post-hoc Validation Run**

   User optionally supplies known ligand labels or known-site residues after
   production outputs are frozen. The platform reports retrospective coverage
   metrics without changing production outputs.

4. **Benchmark Policy Comparison**

   Advanced users compare baseline, recall-driven, and MMEF policy decisions on
   frozen evidence. This remains benchmark-only for MVP.

## 9. MVP Report Contents

The MVP report should include:

- target identity and aliases;
- input file provenance and checksums;
- GROBID/article parsing summary;
- paper relevance result with evidence;
- accepted and rejected residue mentions;
- target attribution audit;
- mapping table with ambiguity;
- Fpocket candidate descriptors and source files;
- normalized descriptor values used for ranking;
- literature-to-candidate match audits;
- selected pocket identity and whether it is merged or unmerged;
- ranking score and explanation;
- generated grid metrics and artifact paths;
- warnings and limitations;
- optional post-hoc validation metrics clearly separated from production
  ranking;
- full artifact manifest.

The report should clearly separate:

- predicted geometry;
- literature-supported evidence;
- benchmark or retrospective validation labels.

## 10. Streamlit UI Requirements

The first Streamlit UI should be a local workflow surface, not a marketing page.

Required UI sections:

- target setup: target name, gene symbol, UniProt ID, aliases;
- input upload/select: one PDB/mmCIF and one or more PDFs;
- service checks: GROBID, Ollama, Docker/Fpocket;
- run control with stage-by-stage progress;
- literature evidence review;
- rejected residue review;
- chain mapping and ambiguity review;
- Fpocket candidate table;
- selected pocket/ranking explanation;
- grid export panel;
- optional post-hoc validation panel;
- downloadable JSON/Markdown/CSV/PDB/grid artifacts.

The UI must not hide scientific uncertainty. It should expose warnings and make
human review easy.

## 11. Risks Before Public Release

High-priority risks:

- real LLM outputs can still violate schemas or produce weak refinement output;
- strict admission semantics currently reject all three benchmark targets;
- MMEF is not calibrated and should not be advertised as validated;
- fallback behavior must be clearly labelled;
- Docker/Fpocket availability may be a common local setup failure;
- large PDFs or structures may expose performance and UX issues;
- generated files under `data/` need a clear Git hygiene policy.

Medium-priority risks:

- mmCIF/PDB edge cases may need broader structure-parser validation;
- protein classes beyond kinase/enzyme/GPCR are not represented;
- ligand coverage metrics are simple retrospective geometric measurements;
- report size can become large for many Fpocket candidates;
- Windows path handling must remain clean in user-facing artifacts.

Low-priority risks:

- UI polish and visualization can lag behind scientific audit correctness;
- policy comparison can remain hidden from basic users until stabilized.

## 12. Definition of Local MVP Complete

The local MVP is complete when a user can:

1. install and configure the project locally;
2. run service preflight checks;
3. provide target identity, one structure, and one or more PDFs;
4. run the end-to-end production analysis without editing Python source;
5. inspect literature evidence and rejected mentions;
6. inspect chain mapping and ambiguity;
7. inspect parsed Fpocket candidates and ranking explanations;
8. export a selected pocket grid;
9. download an auditable report;
10. optionally run post-hoc validation without changing production outputs.

For MVP, the platform may still label strict scientific acceptance as failed
while presenting rankable geometric candidates, provided the report clearly
explains the distinction.

## MVP Readiness Conclusion

The project is ready to move from scientific pipeline construction into local
MVP productization.

The core implementation can run a full literature-to-geometry workflow and
generate selected grids. The three-target benchmark demonstrates technical
end-to-end viability and useful retrospective validation signal. However, the
policy layer remains diagnostic: strict acceptance is too brittle, and MMEF is
not yet validated.

The next implementation milestone should be a Streamlit local UI that exposes
the existing production workflow honestly, with diagnostic and post-hoc
information clearly labelled rather than blended into production ranking.
