# Job Management

This layer creates local analysis workspaces, validates uploaded input files,
persists inputs atomically, and records auditable `FileArtifact` manifest
entries. It does not run GROBID, an LLM, Fpocket, structure parsing, mapping,
matching, grid generation, ranking, or visualization.

## Directory Layout

`JobManager` writes under `AppSettings.file_inputs.job_root_directory`. When the
configured root is `data/jobs`, each job uses:

```text
data/jobs/<job_id>/
├── input/
├── grobid/
├── literature/
├── structure/
├── fpocket/
├── mapping/
├── matching/
├── grid/
└── report/
```

Existing job directories are not deleted by creation or input-save operations.

## Input Validation

Uploaded files are accepted only when they satisfy all of the following:

- basename-only filename with no path separators, drive prefix, absolute path,
  null byte, or parent-directory traversal;
- extension allowed by `FileInputSettings`;
- non-empty content;
- size within the configured PDF or structure limit;
- file signature matching the declared type:
  - PDF starts with `%PDF-`;
  - PDB starts with a recognized PDB record such as `HEADER`, `ATOM`, or
    `HETATM`;
  - mmCIF starts with a `data_` block.

These checks establish input identity and safety only. They do not determine
scientific relevance or parse residue-level biology.

## Artifact Manifest

Every saved input receives:

- a job-relative path, such as `input/paper.pdf`;
- an artifact type (`pdf`, `pdb`, or `mmcif`);
- provenance text;
- a stable artifact ID;
- a SHA-256 checksum;
- the generating module name.

The per-job manifest is stored at `report/artifact_manifest.json`. Artifact IDs
must be unique within that manifest. Duplicate filenames are preserved by adding
a numeric suffix before the extension instead of overwriting an existing file.

Absolute local filesystem paths remain internal to job services and are not
stored in user-facing `FileArtifact` records.

## Failure Handling

Writes use a same-directory temporary file and atomic replacement. If a write
fails, the temporary file is cleaned up and an `ArtifactWriteError` is raised.

Typed exceptions distinguish invalid input type, invalid signature, oversized
input, unsafe filename, duplicate artifact ID, write failure, and missing job.
