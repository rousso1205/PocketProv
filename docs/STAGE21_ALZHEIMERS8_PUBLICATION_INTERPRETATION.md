# Stage 21 Alzheimer’s-8 Publication Interpretation

This document is an interpretation of frozen benchmark outputs only. It does
not introduce new analyses, recomputed metrics, revised policy decisions, or
new scientific claims beyond the existing Stage 8, Stage 19, and Stage 20
outputs.

All counts, candidate totals, coverage values, and target-level outcomes below
are copied from existing frozen outputs. No metric was recomputed for this
document.

## 1. Benchmark Purpose

The Alzheimer’s-8 benchmark extends the local pocket-platform evaluation beyond
the original three-target pilot. Its purpose is to test whether the implemented
literature-guided workflow can produce auditable frozen outputs across a broader
set of Alzheimer’s-relevant proteins while preserving the project’s scientific
guardrails.

The benchmark is not used to tune production thresholds. It is an interpretation
layer over already frozen diagnostic Stage 8 outputs, Stage 19 policy
comparison outputs, and Stage 20 retrospective ligand-validation outputs.

## 2. Eight-Target Dataset Status

The frozen Alzheimer’s-8 set contains eight targets:

| Target | Stage 8 usable in Stage 19 | Stage 20 status |
|---|---:|---|
| ACHE | yes | evaluated |
| BACE1 | yes | evaluated |
| BCHE | yes | evaluated |
| CHRM1 | no | prepared_but_not_evaluable |
| GSK3B | yes | evaluated |
| HDAC2 | no | prepared_but_not_evaluable |
| MAOB | yes | evaluated |
| SIGMAR1 | yes | evaluated |

Stage 19 reported:

- Targets: 8
- Usable targets: 6
- Failed targets: 2

Stage 20 reported:

- Targets: 8
- Preflight passed: 8
- Evaluated targets: 6
- Prepared but not evaluable: 2
- Failed preflight: 0
- Targets with ligand atoms: 8

## 3. Stage 8 Diagnostic Outcomes

Stage 8 is the end-to-end diagnostic production pipeline. It executes the
literature workflow, structure parsing, mapping, Fpocket, matching, ranking,
and grid generation. In this benchmark, Stage 8 produced usable outputs for six
targets and failed before usable evidence for two targets.

For the six usable targets, Stage 8 consistently found rankable geometric
matches and generated selected grids, but strict scientific validation failed
because no candidate passed the hard matching-pocket acceptance gate.

| Target | Technical success | Relevant paper | Fpocket candidates | Rankable geometric matches | Best recall | Best precision | Best Jaccard | Selected result | Final grid points |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| ACHE | yes | yes | 49 | 13 | 0.870 | 0.571 | 0.250 | pocket1 | 420 |
| BACE1 | yes | yes | 57 | 17 | 0.833 | 0.767 | 0.271 | pocket2 | 473 |
| BCHE | yes | yes | 29 | 3 | 0.885 | 0.080 | 0.067 | pocket1 | 399 |
| GSK3B | yes | yes | 83 | 24 | 1.000 | 0.280 | 0.121 | pocket1 | 498 |
| MAOB | yes | yes | 50 | 13 | 0.714 | 0.600 | 0.268 | pocket2 | 355 |
| SIGMAR1 | yes | yes | 38 | 18 | 0.769 | 0.500 | 0.189 | pocket2 | 389 |

For CHRM1, Stage 8 reported technical success `no`, relevant paper `no`,
Fpocket candidates `0`, rankable geometric matches `0`, and final grid points
`0`. The Stage 19 failure reason was:

`residue-level binding evidence requires residue notation in evidence or reason`

For HDAC2, Stage 8 reported technical success `no`, relevant paper `yes`,
Fpocket candidates `0`, rankable geometric matches `0`, and final grid points
`0`. The Stage 19 failure reason was a refinement schema failure in which six
accepted mentions had confidence values greater than the locked maximum of 1.

## 4. Stage 19 Policy Comparison Outcomes

Stage 19 compared admission policies using frozen Stage 8 evidence only. Ligand
coordinates, known binding sites, and post-hoc validation outcomes were not used
in Stage 19.

Stage 19 aggregate results:

| Policy | Evaluated targets | Eligible candidates | Strict accepted | Targets with eligible | Targets with strict |
|---|---:|---:|---:|---:|---:|
| baseline_hard_threshold | 6 | 0 | 0 | 0 | 0 |
| recall_driven | 6 | 11 | 0 | 5 | 0 |
| mmef | 6 | 0 | 0 | 0 | 0 |

Per-target policy results:

| Target | Stage 8 usable | Total candidates | Rankable geometric | Baseline eligible | Recall eligible | MMEF eligible | Policy disagreement |
|---|---:|---:|---:|---:|---:|---:|---:|
| ACHE | yes | 49 | 13 | 0 | 2 | 0 | yes |
| BACE1 | yes | 57 | 17 | 0 | 2 | 0 | yes |
| BCHE | yes | 29 | 3 | 0 | 1 | 0 | yes |
| CHRM1 | no | null | 0 | null | null | null | null |
| GSK3B | yes | 83 | 24 | 0 | 3 | 0 | yes |
| HDAC2 | no | null | 0 | null | null | null | null |
| MAOB | yes | 50 | 13 | 0 | 0 | 0 | no |
| SIGMAR1 | yes | 38 | 18 | 0 | 3 | 0 | yes |

Targets with policy disagreement were ACHE, BACE1, BCHE, GSK3B, and SIGMAR1.
Targets without policy evaluation were CHRM1 and HDAC2.

These results show policy sensitivity in the diagnostic layer. They do not show
that one policy is statistically superior.

## 5. Stage 20 Retrospective Ligand-Validation Outcomes

Stage 20 used target-local post-hoc validation references and local PDB HETATM
records. Ligand coordinates and known residues were retrospective labels only.
They were not used for Stage 8 matching, ranking, grid generation, or Stage 19
policy decisions.

Stage 20 aggregate results:

- Preflight passed: 8
- Evaluated targets: 6
- Prepared but not evaluable: 2
- Failed preflight: 0
- Targets with ligand atoms: 8
- Mean ligand box coverage: 0.553
- Mean ligand grid coverage: 0.556
- Mean alpha-sphere coverage: 0.556

Per-target Stage 20 outcomes:

| Target | Preflight | Status | Stage 8 usable | Ligand atoms | Box | Grid | Alpha | Known residues |
|---|---|---|---:|---:|---:|---:|---:|---:|
| ACHE | pass | evaluated | yes | 60 | 0.483 | 0.500 | 0.500 | null (known_site_residues_not_supplied) |
| BACE1 | pass | evaluated | yes | 52 | 0.500 | 0.500 | 0.500 | 1.000 |
| BCHE | pass | evaluated | yes | 15 | 1.000 | 1.000 | 1.000 | null (known_site_residues_not_supplied) |
| CHRM1 | pass | prepared_but_not_evaluable | no | 21 | null (stage8_evidence_not_usable) | null (stage8_evidence_not_usable) | null (stage8_evidence_not_usable) | null (known_site_residues_not_supplied) |
| GSK3B | pass | evaluated | yes | 44 | 0.500 | 0.500 | 0.500 | 0.833 |
| HDAC2 | pass | prepared_but_not_evaluable | no | 57 | null (stage8_evidence_not_usable) | null (stage8_evidence_not_usable) | null (stage8_evidence_not_usable) | null (known_site_residues_not_supplied) |
| MAOB | pass | evaluated | yes | 44 | 0.500 | 0.500 | 0.500 | null (known_site_residues_not_supplied) |
| SIGMAR1 | pass | evaluated | yes | 63 | 0.333 | 0.333 | 0.333 | null (known_site_residues_not_supplied) |

## 6. Why Six Targets Are Evaluable And Two Are Not

The six evaluable targets passed enough Stage 8 workflow steps to generate
usable Stage 19 policy evidence and Stage 20 retrospective geometry comparisons.
Each of these six had technical Stage 8 success, rankable geometric matches,
and non-empty selected grids.

CHRM1 and HDAC2 are not evaluable because their frozen Stage 8 outputs do not
contain usable downstream evidence. CHRM1 failed at paper relevance because the
relevance output did not satisfy the residue-notation contract. HDAC2 failed at
literature refinement because accepted mention confidence values violated the
locked schema range.

Stage 20 confirmed that validation ligands exist for all eight targets, but
ligand availability alone cannot make a failed Stage 8 target evaluable. That
separation is scientifically important: retrospective ligand information must
not rescue or alter production evidence.

## 7. Per-Target Interpretation

### ACHE

ACHE produced technical Stage 8 success, 49 Fpocket candidates, 13 rankable
geometric matches, and a selected unmerged result `pocket1`. Strict validation
failed through `matching_pocket_missing`, while Stage 20 reported ligand box,
grid, and alpha-sphere coverage values around 0.5. Stage 19 found two
recall-driven eligible candidates and no eligible candidates for the baseline
hard-threshold or MMEF policies.

### BACE1

BACE1 produced technical Stage 8 success, 57 Fpocket candidates, 17 rankable
geometric matches, and selected result `pocket2`. Stage 20 reported ligand box,
grid, and alpha-sphere coverage of 0.500 and known-site residue recall of
1.000. Stage 19 found two recall-driven eligible candidates and no eligible
candidates under baseline hard-threshold or MMEF.

### BCHE

BCHE produced technical Stage 8 success, 29 Fpocket candidates, 3 rankable
geometric matches, and selected result `pocket1`. Stage 20 reported ligand box,
grid, and alpha-sphere coverage of 1.000. Stage 19 found one recall-driven
eligible candidate and no eligible candidates under baseline hard-threshold or
MMEF.

### CHRM1

CHRM1 was not Stage 8 usable. It has a validation ligand reference and passed
Stage 20 preflight, but its retrospective metrics remain null because Stage 8
evidence was not usable. The frozen failure reason indicates a residue-notation
contract issue in the relevance stage.

### GSK3B

GSK3B produced technical Stage 8 success, 83 Fpocket candidates, 24 rankable
geometric matches, and selected result `pocket1`. Stage 20 reported ligand box,
grid, and alpha-sphere coverage of 0.500 and known-site residue recall of
0.833. Stage 19 found three recall-driven eligible candidates and no eligible
candidates under baseline hard-threshold or MMEF.

### HDAC2

HDAC2 was not Stage 8 usable. It has a validation ligand reference and passed
Stage 20 preflight, but its retrospective metrics remain null because Stage 8
evidence was not usable. The frozen failure reason indicates a locked-schema
confidence-formatting issue in refinement output.

### MAOB

MAOB produced technical Stage 8 success, 50 Fpocket candidates, 13 rankable
geometric matches, and selected result `pocket2`. Stage 20 reported ligand box,
grid, and alpha-sphere coverage of 0.500. Stage 19 found no eligible candidates
under baseline hard-threshold, recall-driven, or MMEF, and reported no policy
disagreement for this target.

### SIGMAR1

SIGMAR1 produced technical Stage 8 success, 38 Fpocket candidates, 18 rankable
geometric matches, and selected result `pocket2`. Stage 20 reported ligand box,
grid, and alpha-sphere coverage of 0.333. Stage 19 found three recall-driven
eligible candidates and no eligible candidates under baseline hard-threshold or
MMEF.

## 8. Ligand Coverage Versus Policy Outcomes

The Stage 20 ligand coverage outcomes provide retrospective context for the
Stage 19 policy comparison, but they do not prove biological correctness and
must not be interpreted as production evidence.

For several evaluable targets, Stage 20 reported non-null ligand coverage while
Stage 19 baseline hard-threshold and MMEF produced zero eligible candidates.
This supports the need to discuss strict hard-threshold behavior carefully. It
does not establish that the recall-driven policy is superior, because the
benchmark is small and the retrospective ligand overlay is not a production
input.

The MAOB result is also important: Stage 20 reported ligand coverage of 0.500
while Stage 19 reported no eligible candidates for all three policies. This
shows that retrospective ligand overlap and literature-policy eligibility are
not interchangeable measurements.

## 9. Strict Validation Failure Versus Geometric Failure

Strict validation failure does not mean that geometry failed. In the six usable
targets, Stage 8 found rankable geometric matches and selected grids, while
strict accepted matches remained zero.

The dominant strict-failure pattern was `matching_pocket_missing`, associated
with candidates that did not pass the hard Jaccard-style acceptance condition.
This is different from having no Fpocket candidates, no rankable geometric
matches, or no grid. The frozen outputs therefore distinguish geometric
candidate discovery from strict literature-overlap acceptance.

## 10. Recall-Driven Eligibility Is Useful But Not Production Default

Stage 19 found 11 recall-driven eligible candidates across five of the six
evaluated targets. This makes recall-driven eligibility useful as a diagnostic
comparison policy because it exposes candidates that hard-threshold admission
does not admit.

However, this observation is not enough to make recall-driven eligibility a
production default. The current benchmark is small, retrospective ligand
coverage is not production evidence, and no statistical superiority claim is
supported. Recall-driven eligibility should remain an evaluation policy until
larger benchmark evidence is available.

## 11. Why MMEF Should Not Be Promoted Yet

Stage 19 reported zero MMEF eligible candidates and zero MMEF strict accepted
candidates across six evaluated targets. This does not prove that MMEF
underperforms generally. It only describes the current frozen benchmark under
the current policy configuration.

MMEF should not be promoted because the benchmark does not yet support a
positive production claim for it. It also should not be discarded based on this
pilot. A larger benchmark with target diversity, externally curated reference
sets, and clear ablation analyses is required before making any policy-default
decision.

## 12. Technical Success Versus Scientific Success

| Aspect | Interpretation |
|---|---|
| Technical execution | Stage 8 produced usable diagnostic outputs for six of eight targets. |
| Policy evaluation | Stage 19 completed policy comparison for six usable targets. |
| Biological validation | Stage 20 was retrospective only and evaluated six targets while preserving two as non-evaluable. |
| Publication evidence | The benchmark supports pilot-level feasibility and auditability, not statistical superiority. |

This distinction should remain explicit in any manuscript. Technical execution,
policy eligibility, and retrospective ligand overlap are different claims.

## 13. Publication-Ready Claims Supported By Current Evidence

The current evidence supports the following limited claims:

- The platform can run a frozen, auditable diagnostic workflow over an
  Alzheimer’s-relevant eight-target benchmark.
- Six targets produced usable Stage 8 evidence, Stage 19 policy comparison, and
  Stage 20 retrospective validation outputs.
- The workflow preserves strict separation between production evidence and
  post-hoc ligand validation.
- The benchmark exposes the difference between strict hard-threshold admission
  and recall-driven diagnostic eligibility.
- Missing values are preserved as null with explicit reasons.
- Ranking scores are treated as scores, not probabilities.

These are feasibility, reproducibility, and auditability claims.

## 14. Claims Not Yet Supported

The current evidence does not support the following claims:

- Recall-driven eligibility is superior to other policies.
- MMEF is inferior or generally ineffective.
- Ligand coverage proves biological correctness.
- Strict validation failure means the selected geometry is wrong.
- The benchmark demonstrates statistical superiority of any policy.
- The platform is publication-ready for autonomous pocket selection without
  human review.
- The current threshold configuration is optimal across protein classes.

## 15. Limitations

The benchmark has several limitations:

- Only six of eight targets are technically evaluable downstream.
- CHRM1 and HDAC2 require upstream Stage 8 robustness fixes before policy or
  ligand-validation interpretation.
- The benchmark remains small for methods-performance claims.
- Known-site residue labels were not supplied for most targets.
- Retrospective ligand coverage is available, but it is not a substitute for
  independently curated biological ground truth.
- Strict accepted matches were zero across evaluated targets.
- Stage 19 reported placeholder literature pocket ID warnings from frozen
  diagnostic output provenance gaps.

## 16. Statistical Scope

Eight targets are a pilot benchmark. Six technically evaluable targets are
insufficient for statistical superiority claims. The results demonstrate
feasibility and engineering reproducibility rather than universal performance.

No hypothesis testing or significance testing should be interpreted from these
outputs. Any manuscript should avoid language that implies statistical
dominance, generalization across protein families, or validated production
superiority.

## 17. Future Benchmark Expansion

The next benchmark should expand from 8 targets to 20-30 proteins before
attempting policy promotion or performance claims. Expansion should include:

- additional Alzheimer’s-relevant targets;
- kinases, proteases, enzymes, GPCRs, and transporters;
- cryptic pockets;
- allosteric pockets;
- shallow and solvent-exposed sites;
- interface or multimeric pockets;
- external validation datasets with independently curated known pockets.

This expansion should preserve the existing separation between production
outputs and retrospective validation labels.

## 18. Recommended Next Publication Experiments

Recommended next experiments are:

1. Repair upstream Stage 8 robustness for CHRM1-style relevance formatting and
   HDAC2-style refinement confidence formatting, then rerun and refreeze those
   targets.
2. Add independently curated known-site residue sets for the six currently
   evaluable targets where such references are available.
3. Expand to 20-30 proteins before drawing policy-comparison conclusions.
4. Compare against baseline Fpocket descriptor ranking without literature-guided
   policy admission.
5. Add ablation analyses separating literature recall, contact geometry,
   Jaccard, precision, descriptor normalization, and ranking contribution.
6. Keep all ligand and known-pocket labels post-hoc only.
7. Maintain human-review checkpoints for ambiguous mappings, sparse literature
   residue lists, and low-Jaccard/high-recall candidates.

The current Alzheimer’s-8 benchmark is a strong publication-preparation
artifact, but the manuscript should frame it as pilot feasibility and
auditability evidence rather than final performance proof.
