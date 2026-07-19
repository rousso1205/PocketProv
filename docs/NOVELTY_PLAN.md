# Novelty Plan

The project priority is an open-source, locally runnable protein binding-pocket
platform. Publication is optional. The selected novelty is:

> Explainable consensus pocket prioritization using literature evidence,
> Fpocket geometry, P2Rank agreement, residue-mapping quality, and evidence
> completeness.

## 1. Baseline Platform Workflow

The baseline MVP accepts a target protein name, optional identifiers, one
PDB/mmCIF structure, and one or more scientific PDFs. PDFs are converted to
structured text with GROBID. Literature modules later classify relevance,
extract residue-level pocket evidence, reject artifacts and comparison-protein
mentions, and map retained residues onto compatible structure chains.

Fpocket provides geometric candidate pockets and alpha spheres. Literature
evidence filters, prioritizes, and audits those candidates. Selected candidates
are converted into a grid representation and exported with complete provenance.

## 2. User Problem Addressed

Users need a local, auditable way to connect scattered residue-level literature
evidence to actual 3D pocket candidates. The platform should help researchers
understand why a pocket was prioritized, which evidence supported it, which
evidence was missing, and which ambiguous mappings still need human review.

## 3. Limitation Of Fpocket-Only Ranking

Fpocket ranks geometric cavities from structure-derived descriptors. It does not
know which residues have been discussed in binding-site literature for the
requested target, and it cannot by itself distinguish a biologically relevant
literature-supported site from a plausible but unsupported cavity.

## 4. Limitation Of Literature-Only Ranking

Literature residue evidence does not directly define a 3D cavity. Text evidence
can be incomplete, ambiguous, target-confused, or mapped to multiple equivalent
chains. A literature-only method risks prioritizing residue lists without
checking whether they correspond to a real geometric pocket.

## 5. Proposed Consensus Evidence Model

The consensus model treats each pocket candidate as an evidence bundle rather
than a probability. Candidate support may include:

- literature residue recall;
- candidate precision against mapped literature residues;
- residue-set Jaccard similarity;
- residue-mapping confidence and ambiguity state;
- evidence completeness;
- Fpocket score, druggability score, volume, and alpha-sphere descriptors;
- optional P2Rank agreement.

Missing evidence remains missing. The ranking layer must not invent positive
defaults for unavailable descriptors.

## 6. Explainable Score Components

Each score component should be reported separately with denominator provenance:

- `literature_recall`: fraction of denominator literature residues matched by
  the candidate.
- `candidate_precision`: fraction of candidate residues supported by mapped
  literature evidence.
- `jaccard_similarity`: overlap between literature and candidate residue sets.
- `mapping_quality`: aggregate confidence from sequence/chain mapping.
- `evidence_completeness`: whether accepted residues have source spans and
  whether rejected mentions have reasons.
- `fpocket_geometry`: parsed Fpocket descriptors when available.
- `p2rank_agreement`: optional agreement with P2Rank candidate predictions.

Ranking scores are not biological probabilities.

## 7. Optional P2Rank Adapter

P2Rank should remain an optional adapter. The baseline MVP must work without it.
If added, the adapter should:

- run only when configured;
- preserve raw P2Rank outputs as artifacts;
- parse P2Rank pocket candidates and scores without treating them as
  probabilities;
- match P2Rank candidates to Fpocket candidates by geometry/residue overlap;
- report agreement, disagreement, and missing P2Rank evidence explicitly.

## 8. Required Future Schema Additions

Future schema additions may include:

- `P2RankCandidate`;
- `P2RankRunResult`;
- `ConsensusEvidenceBundle`;
- `ConsensusScoreComponent`;
- `CrossDetectorAgreement`;
- explicit source offsets for structured article sections if needed;
- richer denominator provenance for multi-source consensus scores.

These additions should be versioned carefully and should not alter locked
schema behavior without a deliberate migration.

## 9. Required Future Modules

Required modules for the consensus plan:

- article relevance classification;
- residue and literature-pocket extraction;
- extraction refinement and target attribution;
- structure parsing;
- sequence and chain mapping;
- spatial clustering and interface resolution;
- Fpocket execution and parsing;
- literature-to-Fpocket matching;
- pocket merging;
- grid construction;
- ranking and reporting;
- optional P2Rank execution/parsing;
- optional consensus agreement layer.

## 10. MVP Features Versus Optional Publication Features

MVP features:

- local job and artifact management;
- GROBID PDF parsing;
- structured article cleaning;
- locked schemas;
- Fpocket-based geometric candidates;
- literature-to-geometry matching;
- auditable reporting and exports.

Optional publication features:

- P2Rank adapter;
- consensus evidence model;
- formal benchmark suite;
- ablation experiments;
- cross-target evaluation;
- comparison against Fpocket-only and P2Rank-only baselines.

## 11. Benchmark Plan

Benchmarks should use public structures, public papers, and reproducible local
runs. Suggested benchmark dimensions:

- targets with well-described small-molecule binding residues;
- structures with and without bound ligands;
- single-chain and multi-chain assemblies;
- equivalent-chain ambiguity;
- interface pockets;
- fragmented Fpocket pockets;
- papers containing comparison proteins.

Bound ligands are retrospective validation only, not production ranking inputs.

## 12. Ablation Experiments

Potential ablations:

- Fpocket-only ranking;
- literature-only residue matching;
- Fpocket plus literature recall;
- Fpocket plus mapping quality;
- Fpocket plus evidence completeness;
- consensus without P2Rank;
- consensus with optional P2Rank agreement;
- consensus without pocket merging.

Each ablation should report the same metrics and preserve missing evidence as
missing.

## 13. Scientific Limitations

The consensus score is an explainable prioritization score, not a biological
probability. Literature evidence can be incomplete or wrong. PDB/mmCIF
structures may omit biologically relevant conformations. Equivalent-chain and
interface ambiguity requires explicit handling and may need human review.

No method should infer residues from general protein knowledge without source
evidence. No method should use ligand coordinates for production ranking unless
the user explicitly chooses validation mode.

## 14. Fully Open-Source Dependency List

Core open-source dependencies:

- Python;
- Pydantic and pydantic-settings;
- GROBID;
- Fpocket;
- Biopython;
- Gemmi;
- NumPy;
- SciPy;
- scikit-learn;
- py3Dmol;
- httpx;
- lxml;
- pytest;
- ruff;
- mypy;
- Docker Compose.

Optional open-source dependency:

- P2Rank.

## 15. Phased Implementation Schedule

Phase 1: lock project contracts, schemas, configuration, job management, GROBID
parsing, and replaceable LLM client plumbing.

Phase 2: implement article relevance and residue extraction with strict
evidence preservation and target attribution.

Phase 3: implement PDB/mmCIF parsing, sequence mapping, chain ambiguity
preservation, and spatial clustering.

Phase 4: implement Fpocket execution/parsing, literature-to-geometry matching,
pocket merging, grid construction, and reporting.

Phase 5: implement visualization and local workflow orchestration.

Phase 6: optionally add P2Rank and the consensus agreement layer.

Phase 7: optionally run benchmarks, ablations, and publication-oriented
analysis.
