# Sequence Mapping

This milestone maps refined literature residue mentions onto compatible parsed
protein chains using sequence correspondence. It does not perform spatial
clustering, interface-pocket resolution, Fpocket matching, ligand validation,
ranking, visualization, or Streamlit orchestration.

## Responsibility

The mapper accepts:

- requested target identity
- optional canonical or construct sequence
- refined target-attributed literature residue mentions
- parsed `ProteinStructureSummary` or `StructureParseResult`
- configured identity and coverage thresholds

It returns:

- locked `MappingResult`
- chain-level alignment audit records
- residue correspondence rows
- residue mapping attempts
- unmatched mention records
- warnings

## Alignment

When a target or construct sequence is available, every parsed protein chain is
globally aligned with Biopython `PairwiseAligner`. The mapper calculates:

- sequence identity
- query coverage
- chain coverage
- conservative coverage, stored in `SequenceAlignmentSummary.coverage`
- alignment score
- gap count
- explicit query-position to chain-position correspondence rows

Chains below the configured identity or coverage thresholds are rejected and kept
in the audit trail with a reason.

## Residue Correspondence

Literature residue numbers are interpreted as 1-based positions in the supplied
canonical or construct sequence for this stage. The sequence correspondence table
then maps those positions to parsed structure residues in chain order. This
handles numbering shifts, insertion codes, structure insertions, structure
deletions, and engineered substitutions without trusting PDB residue numbering as
the primary correspondence.

When no target sequence is supplied, the mapper uses an explicit
`direct_numbering_without_target_sequence` fallback. This fallback maps only exact
residue-number and insertion-code matches and emits a warning. It is lower
confidence than sequence alignment and is intended as an auditable stopgap, not a
substitute for sequence-aware mapping.

## Ambiguity

All compatible candidates are preserved. If one literature residue maps to
multiple compatible chains, the mapper creates an ambiguous
`ResolvedResidueMapping` with no selected candidate. Equivalent homomer chains and
near-equivalent chains therefore remain unresolved until spatial clustering,
explicit user selection, or human review.

Explicit chain IDs in literature restrict candidate chains, but missing chain IDs
do not permit silent selection.

## Rejection And Warning Reasons

The audit output records reasons for:

- low sequence identity
- low sequence coverage
- explicit literature chains absent from compatible chains
- query residues aligned to deletions
- aligned residues absent from parsed structure residues
- engineered substitutions or residue-name mismatches
- direct-numbering mismatches
- unresolved literature residues

## Scientific Boundaries

This module does not infer residues from general protein knowledge. It does not
resolve interface pockets, use coordinates to choose a chain, use Fpocket output,
or use bound ligands for production ranking. A mapping confidence is a mapping
score, not a biological probability.
