# GSK3B Stage 3 Structure Validation

Stage 3 starts from the Stage 2 refined literature report and a local PDB or
mmCIF structure. It runs only:

1. input registration through the job manager
2. Gemmi structure parsing
3. direct literature-residue to PDB residue mapping
4. mapping completeness and ambiguity reporting

It does not run Fpocket, pocket matching, merging, ranking, grid generation,
ligand-coordinate validation, visualization, or Streamlit.

## Inputs

Default structure:

```text
data/validation/gsk3b/input/6AE3.pdb
```

Default Stage 2 report:

```text
data/validation/gsk3b/reports/stage2/refined_literature_pockets.json
```

## Outputs

The runner writes:

- `parsed_structure_summary.json`
- `mapped_residues.json`
- `structure_validation.md`

to:

```text
data/validation/gsk3b/reports/stage3/
```

## Mapping Policy

When no canonical or construct target sequence is supplied, the existing
sequence mapper uses explicit direct residue numbering fallback. Chain
ambiguity is preserved: if a literature residue maps to multiple compatible
chains, all chain candidates remain in the output and no chain is silently
selected.

The output distinguishes mention-level evidence from unique residue identities.
Repeated literature mentions remain separate audit records when they come from
different evidence locations.

## Run Command

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage3_structure.py
```

Optional arguments:

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage3_structure.py `
  --structure data\validation\gsk3b\input\6AE3.pdb `
  --refined-literature data\validation\gsk3b\reports\stage2\refined_literature_pockets.json `
  --report-directory data\validation\gsk3b\reports\stage3
```
