# Structure Parsing

This milestone adds local PDB/mmCIF ingestion only. It does not perform sequence
alignment, chain resolution, spatial clustering, pocket matching, Fpocket
execution, ranking, visualization, or ligand-based validation.

## Responsibility

The structure parser resolves a validated structure `FileArtifact` through the
job artifact manifest, parses the source file with Gemmi, and returns:

- `ProteinStructureSummary`
- source `FileArtifact` metadata
- parsed model IDs
- per-residue audit details
- `WarningRecord` entries for human review

No rewritten structure file is produced in this milestone. The original input is
left intact, including ligands, ions, waters, and unsupported records.

## Inputs

- A job ID managed by `JobManager`
- A manifest-backed `FileArtifact` whose `artifact_type` is `pdb` or `mmcif`
- A job-relative artifact path

Absolute artifact paths and paths escaping the job directory are rejected.

## Parsed Content

The parser preserves:

- structure ID and source artifact ID
- file format
- model IDs
- chain IDs, including blank chain IDs
- residue names, residue numbers, insertion codes, and original numbering
- standard and explicitly supported modified amino acids
- heavy-atom coordinates
- C-alpha coordinates when present
- residue centroids
- chain sequences
- hetero compounds classified as ligand, ion, or water

The locked `ProteinStructureSummary` schema stores one representative coordinate
per residue. In this implementation that coordinate is the heavy-atom centroid.
Detailed C-alpha and heavy-atom coordinates are retained in parser audit records
returned by `StructureParseResult`.

## Warnings

The parser emits warnings for:

- multiple models
- blank chain IDs
- alternate atom locations
- missing C-alpha coordinates
- incomplete standard amino-acid backbone atoms
- modified/non-standard amino acids
- duplicate residue identifiers
- unsupported PDB records

Warnings are audit records, not automatic failures. Later modules or a human
review step can decide whether a warning blocks downstream analysis.

## Failures

The parser raises typed platform errors when:

- the artifact is not present in the job manifest
- the artifact path is absolute or escapes the job directory
- the artifact type is unsupported
- Gemmi cannot parse the structure
- PDB coordinate columns are malformed
- coordinates are non-finite
- the parsed structure contains no protein residues

## Scientific Boundaries

This module does not infer missing atoms, infer missing residues, choose a single
model for the user, align literature residues to chains, or use bound ligands for
ranking. Hetero compounds are parsed to preserve the original structural context
and support future retrospective validation, but ligand coordinates are not
production ranking evidence.
