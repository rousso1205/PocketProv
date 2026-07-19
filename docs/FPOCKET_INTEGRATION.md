# Fpocket Integration

This milestone adds local Fpocket execution and complete raw-output parsing. It
does not implement literature-to-pocket matching, pocket merging, ranking, grid
generation, ligand validation, visualization, or Streamlit orchestration.

## Runner

`FpocketRunner` accepts a validated PDB `FileArtifact` that must resolve through
the job artifact manifest. It invokes Fpocket with `subprocess.run` using an
argument list and `shell=False`.

The runner uses:

- configured executable path
- configured timeout
- configured extra arguments
- configured raw-output retention policy
- job-local `fpocket/` output directory

It captures:

- stdout
- stderr
- return code
- duration
- raw output directory

Stdout, stderr, the raw output directory, and parsed Fpocket files are registered
as job-relative `FileArtifact` records. Absolute local paths are not exposed in
the returned run model.

## Parsed Files

The parser reads:

- `*_info.txt`
- `pocket*_atm.pdb`
- `pocket*_vert.pqr`

The parser preserves:

- Fpocket score
- druggability score
- volume
- alpha-sphere count
- mean alpha-sphere radius when present
- complete deduplicated residue set
- complete pocket atom audit records
- alpha-sphere coordinates
- alpha-sphere radii when present
- pocket atom artifact
- pocket vertex artifact in `source_files`
- descriptor provenance
- warnings

## Residue Identity

Residues are deduplicated by full residue identity:

- chain ID
- residue name
- residue number
- insertion code

Blank chain IDs are preserved as blank strings. Insertion codes are preserved
from fixed-width PDB/PQR residue fields.

## Missing Descriptors

Missing scientific metrics remain `None`. The parser records
`missing_descriptor_reasons` rather than inventing zero or positive fallback
values. Parsed numerical zero, such as an Fpocket score of `0.0` or volume of
`0.0`, remains a real parsed value and is distinguishable from missing data.

## Descriptor Normalization

The parser preserves raw Fpocket descriptor values unchanged. It does not
normalize score, druggability, volume, alpha-sphere count, or mean
alpha-sphere radius for ranking.

Ranking uses a separate per-analysis-job normalization stage documented in
`docs/DESCRIPTOR_NORMALIZATION.md`. Raw descriptor values remain auditable on
`FpocketCandidate.descriptors`; normalized values are separate ranking inputs.

## Errors

Typed errors are raised for:

- executable unavailable
- timeout
- non-zero exit
- invalid input
- missing expected output directory
- missing expected Fpocket files
- malformed Fpocket output
- artifact write failure

## Scientific Boundaries

This module parses real Fpocket geometry. It does not approximate pockets as
center-plus-fixed-radius spheres. It does not use bound ligands for ranking and
does not compare literature residues to Fpocket candidates. Those stages remain
separate downstream milestones.
