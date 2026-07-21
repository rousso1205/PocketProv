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

## Docker Runner

`DockerFpocketRunner` is an optional backend for local machines where Fpocket is
available through Docker instead of a native executable. The default
`runner_mode` remains `native`, so existing native behavior is unchanged.

Docker mode uses the same validated PDB `FileArtifact` contract as the native
runner. It resolves the source artifact through the job manifest, copies the PDB
into a dedicated job-local staging directory, and invokes Docker with an argument
list and `shell=False`.

Conceptual command:

```powershell
docker run --rm -v <host-job-fpocket-docker-work>:/workdir fpocket/fpocket:4.2.3 fpocket -f /workdir/<input-file>
```

The absolute host path is used only inside the subprocess argument list so
Docker Desktop can mount the local job directory, including Windows paths with
spaces. User-facing artifacts and reports retain only job-relative paths.

Docker mode registers:

- staged PDB copy
- stdout artifact
- stderr artifact
- raw output directory
- parsed Fpocket files from the existing parser

The original input artifact is preserved unchanged. Incomplete staging files are
cleaned up when staging fails.

## Docker Configuration

Relevant environment settings:

```powershell
POCKET_PLATFORM__FPOCKET__RUNNER_MODE=docker
POCKET_PLATFORM__FPOCKET__DOCKER_EXECUTABLE_PATH=docker
POCKET_PLATFORM__FPOCKET__DOCKER_IMAGE=fpocket/fpocket:4.2.3
POCKET_PLATFORM__FPOCKET__DOCKER_WORK_DIRECTORY=/workdir
```

`DOCKER_IMAGE` must name an image that already exists locally. The platform does
not run `docker pull` automatically. `DOCKER_WORK_DIRECTORY` must be an absolute
Linux container path.

## Docker Preflight

Before a real Docker-backed run, use the preflight method or equivalent commands
to check:

```powershell
docker info
docker image inspect fpocket/fpocket:4.2.3
docker run --rm fpocket/fpocket:4.2.3 fpocket --help
```

The preflight also verifies that the manifest-backed PDB exists, is non-empty,
and that the job `fpocket/docker_work/` directory is writable.

Typed Docker errors distinguish:

- Docker CLI unavailable
- Docker daemon unavailable
- configured image unavailable locally
- invalid Docker runner configuration
- input staging failure
- container timeout
- non-zero container exit
- missing raw output directory

## Real 6AE3 Smoke Test

After installing or building the pinned local image, a manual local smoke test
can be run outside the test suite:

```powershell
$env:POCKET_PLATFORM__FPOCKET__RUNNER_MODE="docker"
$env:POCKET_PLATFORM__FPOCKET__DOCKER_IMAGE="fpocket/fpocket:4.2.3"
.\.venv\Scripts\python.exe -m pytest tests/fpocket/test_docker_runner.py -p no:cacheprovider
```

For an end-to-end 6AE3 run, use the orchestration layer with Docker mode and a
validated 6AE3 PDB input. The production ranking remains literature-guided and
does not use bound ligand coordinates.

## Docker Troubleshooting

- If the CLI check fails, verify Docker Desktop is installed and `docker` is on
  `PATH`.
- If `docker info` fails, start Docker Desktop and wait for the daemon.
- If image inspection fails, install or build `fpocket/fpocket:4.2.3` locally.
- If output is missing, inspect the registered stdout and stderr artifacts.
- If Windows path mounting fails, confirm Docker Desktop file sharing permits
  the job root directory.

## Parsed Files

The parser reads:

- `*_info.txt`
- `pocket*_atm.pdb`
- `pocket*_vert.pqr`

Fpocket builds may place pocket atom and vertex files either directly in the
raw output directory or under a nested `pockets/` directory, such as
`<input>_out/pockets/pocket1_atm.pdb`. Both layouts are supported. If the same
pocket ID and file kind appear in both locations, parsing fails with a typed
malformed-output error rather than combining ambiguous files.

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
