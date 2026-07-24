# Stage 12 Streamlit Preflight and UI Polish

Stage 12 improves the local Streamlit MVP without changing scientific logic.

## Scope

This milestone adds:

- a `Check services only` action;
- display rows for Stage 8 preflight checks;
- clearer local launch instructions;
- a report artifact browser with file-type labels.

It does not change:

- schemas;
- matching thresholds;
- ranking;
- Fpocket parsing;
- grid generation;
- benchmark outputs;
- validation results.

## Preflight-Only Mode

The Streamlit UI now lets the user check local readiness before launching a long
analysis run.

The check-only action uses the existing Stage 8 preflight contract and reports:

- input PDF file;
- input PDB file;
- writable report directory;
- writable job root;
- GROBID;
- Ollama;
- Docker CLI;
- Fpocket Docker image;
- Fpocket Docker help.

Preflight-only mode must not:

- create a scientific analysis job;
- call the LLM for paper analysis;
- run Fpocket analysis;
- write pipeline reports such as `pipeline_state.json` or
  `complete_report.json`.

Some checks contact local services to verify availability, but they do not run
the scientific pipeline.

## Artifact Browser

The generated-artifact table now labels common output categories:

- JSON report;
- Markdown report;
- CSV table;
- PDB structure/grid;
- XYZ grid.

Paths are displayed relative to the selected report directory.

## Local Launch

From CMD:

```cmd
cd /d "C:\Users\ROUSSO\Documents\binding pocket"
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8502
```

Then open:

```text
http://localhost:8502
```

## Required User Warnings

The UI keeps the MVP guardrails visible:

- ranking scores are scores, not probabilities;
- ligands are retrospective only;
- strict validation may fail despite rankable pockets;
- missing values are unavailable, not zero;
- Fpocket alpha spheres are the production geometry source;
- human review remains required.

## Remaining UI Limitations

- The run form still accepts one PDF and one PDB file through the Stage 8
  wrapper.
- mmCIF and multi-paper UI support are deferred.
- There is no interactive 3D viewer yet.
- Policy comparison remains diagnostic.
