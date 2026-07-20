# GSK3B Stage 1 GROBID Validation

This validation runner exercises only the first literature-ingestion stage for
the GSK3B morin paper. It creates a new local job, registers the PDF through the
existing input manager, calls the configured local GROBID service, and writes
fixed user-facing copies of the parsed outputs.

It does not call an LLM, classify relevance, extract residues, parse structures,
run Fpocket, rank pockets, or perform any scientific interpretation.

## Input

```text
data/validation/gsk3b/input/gsk3b_morin_paper.pdf
```

The file is validated as a PDF by the existing job input manager before GROBID
is called.

## Outputs

The runner writes report copies to:

```text
data/validation/gsk3b/reports/stage1/
```

Required files:

- `raw_tei.xml`
- `cleaned_article.txt`
- `structured_article.json`
- `stage1_summary.md`

The original job artifacts remain in the job directory and artifact manifest.
The report copies are for user review and use fixed filenames for easy diffing.

## Summary Contents

`stage1_summary.md` reports:

- title
- whether an abstract is present
- number of sections
- section headings in order
- paragraph count
- figure-caption count
- table-caption count
- excluded administrative sections
- warnings
- artifact-relative paths
- presence or absence of validation strings such as `GSK3B`, `DAPK1`,
  `morin`, `Lys85`, `Asp133`, `Val135`, `Asn64`, and `C-4'`

The summary is a parsing audit only. It must not summarize the paper
scientifically.

## Run Command

Start local GROBID first, then run:

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage1_grobid.py
```

Optional arguments:

```powershell
.\.venv\Scripts\python.exe scripts\run_gsk3b_stage1_grobid.py `
  --input-pdf data\validation\gsk3b\input\gsk3b_morin_paper.pdf `
  --report-directory data\validation\gsk3b\reports\stage1
```

The GROBID base URL and timeouts come from the existing configuration layer,
for example:

```powershell
$env:POCKET_PLATFORM__GROBID__BASE_URL="http://localhost:8070"
```

## Failure Behavior

If GROBID fails, the script raises the existing typed GROBID error. The created
job and registered PDF artifact remain available for audit. Any artifacts
successfully written before the failure are preserved; downstream outputs are
not fabricated.

## Privacy And Paths

The script does not log or persist prompts because it does not call an LLM. The
summary uses artifact-relative paths and does not expose absolute local paths.
