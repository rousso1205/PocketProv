# GSK3B Stage 2 Literature Validation

This validation runner starts from the Stage 1 `StructuredArticle` JSON and
runs only the literature-validation stages:

1. load and validate `StructuredArticle`
2. classify paper relevance with local Ollama
3. stop if the article is irrelevant
4. run initial pocket and residue extraction
5. run deterministic residue filtering
6. run clause-level target attribution
7. run literature-only refinement
8. export a concise auditable summary

It does not run structure parsing, sequence mapping, spatial clustering,
Fpocket, pocket matching, merging, ranking, grid generation, ligand-coordinate
validation, visualization, or Streamlit.

## Input

```text
data/validation/gsk3b/reports/stage1/structured_article.json
```

Target identity:

- target name: `Glycogen synthase kinase-3 beta`
- gene symbol: `GSK3B`
- UniProt accession: `P49841`

## Outputs

The runner writes fixed user-facing files to:

```text
data/validation/gsk3b/reports/stage2/
```

Required files:

- `relevance.json`
- `initial_extraction.json`
- `filtered_mentions.json`
- `target_attribution.json`
- `refined_literature_pockets.json`
- `change_log.json`
- `stage2_summary.md`

Partial files are preserved if a later stage fails. The runner does not
fabricate downstream outputs after failure.

## Validation Expectations

The article is expected to be relevant when it concerns GSK3B, describes morin
binding in the ATP-binding pocket, and preserves residue-level evidence.
Positive relevance decisions must include supporting evidence spans.

Expected valid residue mentions, when explicitly present, include:

- `Asn64`
- `Lys85`
- `Val110`
- `Asp133`
- `Val135`
- `Leu188`
- `Cys199`
- `Gly262`

These are validation checks, not hard-coded extraction outputs.

Deterministic filtering must prevent artifacts such as `His6`, `P21`, `C-2`,
`C-3`, `C-4'`, `C-7`, `N-1`, figure numbers, PDB identifiers, and resolution
values from becoming protein-binding residues.

The target-attribution regression checks the comparison sentence behavior:

- `Asn64` attributed to GSK3B/requested target is retained
- `Glu64` attributed to DAPK1 is rejected
- `Phe162` attributed to DAPK1 is rejected

## Failure Categories

The runner raises a typed `Stage2ValidationError` with one of these categories:

- `malformed_article_input`
- `ollama_unavailable`
- `invalid_relevance_json`
- `irrelevant_article`
- `extraction_schema_failure`
- `filtering_failure`
- `attribution_failure`
- `refinement_failure`

## Run Command

Start local Ollama with the configured model available, then run:

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage2_literature.py
```

Optional arguments:

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage2_literature.py `
  --structured-article data\validation\gsk3b\reports\stage1\structured_article.json `
  --report-directory data\validation\gsk3b\reports\stage2
```

Ollama configuration uses the existing LLM settings, for example:

```powershell
$env:POCKET_PLATFORM__LLM__PROVIDER_NAME="ollama"
$env:POCKET_PLATFORM__LLM__BASE_URL="http://localhost:11434"
$env:POCKET_PLATFORM__LLM__MODEL_NAME="qwen3:1.7b"
```

## Privacy And Scope

The runner does not log the full article. It saves only the requested audit
outputs and schema-validated stage JSON. Summaries use relative report paths and
do not expose absolute local filesystem paths.

## Future Stage 2 Cleanup

1. Add separate mention-level and unique-residue-level counts and metrics.
2. When deterministic fallback is used, label LLM refinement changes as
   `llm_unusable_not_applied` or suppress them from the authoritative summary.
