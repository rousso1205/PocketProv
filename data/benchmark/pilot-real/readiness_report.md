# Stage 9e Real Benchmark Dataset Readiness

- Benchmark ID: pilot-real-three-target-readiness
- Overall status: partially_ready
- Targets: 3
- Ready targets: 0
- Partially ready targets: 0
- Blocked targets: 3
- GSK3B frozen artifacts: missing_required_stage8_artifacts

## Targets

### dhodh-6oc0

- Name: Dihydroorotate dehydrogenase
- Class: enzyme
- PDB ID: 6OC0
- Status: missing_structure
- Structure available: no
- Article available: no
- Full-text status: missing
- Stage 8 output available: yes
- Missing inputs: targets/dhodh-6oc0/literature/article.pdf, targets/dhodh-6oc0/literature/article_metadata.json:declared_full_text, targets/dhodh-6oc0/stage8/pipeline_state.json, targets/dhodh-6oc0/stage8/stage8_metrics.json, targets/dhodh-6oc0/structure/6OC0.pdb
- Warnings: none

### gpcr-pending

- Name: GPCR target pending user selection
- Class: gpcr
- PDB ID: pending
- Status: missing_structure
- Structure available: no
- Article available: no
- Full-text status: missing
- Stage 8 output available: yes
- Missing inputs: targets/gpcr-pending/literature/article.pdf, targets/gpcr-pending/literature/article_metadata.json:declared_full_text, targets/gpcr-pending/stage8/pipeline_state.json, targets/gpcr-pending/stage8/stage8_metrics.json, targets/gpcr-pending/structure/structure.pdb
- Warnings: none

### gsk3b-6ae3

- Name: Glycogen synthase kinase-3 beta
- Class: kinase
- PDB ID: 6AE3
- Status: missing_stage8_output
- Structure available: yes
- Article available: yes
- Full-text status: declared_full_text
- Stage 8 output available: yes
- Missing inputs: targets/gsk3b-6ae3/stage8/pipeline_state.json, targets/gsk3b-6ae3/stage8/stage8_metrics.json
- Warnings: none

## Stage 8 Coupling Review

- Status: partially_generic_with_target_constants
- Inspected file: src/pocket_platform/validation/stage8.py
- Target-specific constants: TARGET_NAME, GENE_SYMBOL, UNIPROT_ACCESSION, TARGET_ALIASES, EXPECTED_STAGE8_RESIDUES

## Stage 9f Prerequisites

- Stage 9f: parameterize Stage 8 target identity before non-GSK3B execution
- dhodh-6oc0: provide targets/dhodh-6oc0/literature/article.pdf
- dhodh-6oc0: provide targets/dhodh-6oc0/literature/article_metadata.json:declared_full_text
- dhodh-6oc0: provide targets/dhodh-6oc0/stage8/pipeline_state.json
- dhodh-6oc0: provide targets/dhodh-6oc0/stage8/stage8_metrics.json
- dhodh-6oc0: provide targets/dhodh-6oc0/structure/6OC0.pdb
- gpcr-pending: provide targets/gpcr-pending/literature/article.pdf
- gpcr-pending: provide targets/gpcr-pending/literature/article_metadata.json:declared_full_text
- gpcr-pending: provide targets/gpcr-pending/stage8/pipeline_state.json
- gpcr-pending: provide targets/gpcr-pending/stage8/stage8_metrics.json
- gpcr-pending: provide targets/gpcr-pending/structure/structure.pdb
- gsk3b-6ae3: provide targets/gsk3b-6ae3/stage8/pipeline_state.json
- gsk3b-6ae3: provide targets/gsk3b-6ae3/stage8/stage8_metrics.json

## Scientific Safety

- Stage 9e did not run Stage 8 or Stage 9d.
- No GROBID, Ollama, Docker, Fpocket, or network downloads were used.
- No expected residue lists were created.
- No ligand data is present in production manifest fields.
- Full-text status is conservative unless parsed outputs already exist.
