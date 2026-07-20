# GSK3B Stage 4 Fpocket Pocket Matching

Stage 4 validates the real Fpocket output for the GSK3B 6AE3 structure against
the literature residues that passed Stage 2 and were mapped in Stage 3.

This runner does not run GROBID, Ollama, Fpocket, pocket merging, ranking, grid
generation, ligand validation, visualization, or Streamlit. It parses existing
Fpocket files and performs literature-residue to alpha-sphere contact matching
with the production matching modules.

## Inputs

- Structure: `data/validation/gsk3b/input/6AE3.pdb`
- Existing Fpocket output: `data/validation/gsk3b/input/6AE3_out/`
- Stage 2 refined literature: `data/validation/gsk3b/reports/stage2/refined_literature_pockets.json`
- Stage 3 mapped residues: `data/validation/gsk3b/reports/stage3/mapped_residues.json`

The real Fpocket output stores `pocket*_atm.pdb` and `pocket*_vert.pqr` files in
a nested `pockets/` directory. The existing parser expects a job-local flat
Fpocket output layout. The Stage 4 validation runner therefore stages copies of
the info file and pocket files into a temporary job directory before parsing.
This is adapter logic only; parsed artifacts remain job-relative and no
scientific values are changed.

## Outputs

Stage 4 writes user-facing validation outputs to:

`data/validation/gsk3b/reports/stage4/`

Required files:

- `fpocket_candidates.json`
- `pocket_match_results.json`
- `pocket_match_table.csv`
- `unique_residue_consolidation.json`
- `stage4_metrics.json`
- `stage4_summary.md`

## Residue Consolidation

Stage 4 preserves both mention-level and unique-residue-level views.

Repeated literature mentions remain auditable through their original mention
IDs and evidence spans. Recall used for scientific validation is calculated
from unique residue identities, not repeated mention counts. Chain-specific
mappings are also preserved because Stage 3 intentionally keeps equivalent
chains A, B, C, and D unresolved.

The GSK3B validation summary separates the eight primary benchmark residues:

- Asn64
- Lys85
- Val110
- Asp133
- Val135
- Leu188
- Cys199
- Gly262

Ser261 is reported as contextual evidence when present and is not silently
treated as one of the eight primary benchmark residues.

## Matching Rules

Stage 4 uses the existing heavy-atom-to-alpha-sphere contact calculation. It
does not use pocket-center distance alone, bound ligand coordinates, expected
pocket IDs, known morin coordinates, or manual chain selection.

Every parsed Fpocket candidate is evaluated. Equivalent chain candidates remain
separate at this stage. No pocket merging or final ranking is performed.

## Pass Criteria

Stage 4 passes when:

- Fpocket output parses successfully.
- At least one candidate pocket is parsed.
- At least one candidate contacts mapped literature-supported residues.
- The best primary benchmark unique-residue recall is at least `0.75`.
- No comparison-target residue is introduced.
- Repeated literature mentions do not inflate recall.
- Matched residues preserve chain and provenance.
- No ligand coordinates or expected candidate IDs influence matching.

The Stage 4 metrics are validation scores, not probabilities.

## Run

```cmd
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage4_pocket_matching.py
```

The command prints the validation job ID, summary path, and pass/fail result.
