# GROBID Integration

The literature parsing layer converts a manifest-resolved PDF artifact into raw
TEI XML and a cleaned `StructuredArticle`. It performs no OCR, summarization,
article relevance classification, residue extraction, target attribution, or
scientific interpretation.

## Inputs

- Existing job ID managed by `JobManager`.
- A PDF `FileArtifact` whose `artifact_id` resolves in the per-job manifest.
- `AppSettings.grobid` values for base URL, connect timeout, read timeout, and
  retry count.

The PDF artifact path must remain relative to the job directory. Absolute paths
or paths escaping the job directory are rejected.

## GROBID Request

`GrobidClient` calls:

```text
POST <base_url>/api/processFulltextDocument
```

The request submits the manifest-resolved PDF as multipart form field `input`.
The client validates successful HTTP status, XML/TEI content type, well-formed
XML, and a TEI root element.

## Outputs

The client writes:

- raw TEI XML under `grobid/`;
- cleaned structured text under `literature/`;
- manifest entries for both generated artifacts.

Both artifact records include provenance, SHA-256 checksums, generated-by
metadata, and job-relative paths only.

The returned `StructuredArticle` preserves:

- title;
- abstract as an ordered section;
- ordered body sections;
- figure captions;
- table captions;
- source ordering through stable section IDs;
- residue, protein, ligand, and chain strings as parsed text.

## Cleaning

The cleaner removes administrative sections by title:

- references;
- acknowledgements;
- funding;
- author contributions;
- conflict-of-interest or competing-interest sections.

Cleaning does not rewrite scientific tokens such as residue notation, ligand
names, protein names, or chain identifiers.

## Local Service

The included Docker Compose service runs GROBID at the default configuration
URL:

```powershell
docker compose up grobid
```

The default base URL is `http://localhost:8070`.

## Failure Modes

Typed errors distinguish service unavailability, timeout, connection failure,
non-success response, invalid response, malformed XML, non-TEI XML, artifact
write failure, and missing job/artifact resolution.
