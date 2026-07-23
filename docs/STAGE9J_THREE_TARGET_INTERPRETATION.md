# Stage 9j Three-Target Interpretation

This document interprets the frozen three-target pilot using:

- frozen Stage 8 diagnostic end-to-end outputs;
- Stage 9h policy benchmark results;
- Stage 9i retrospective ligand and known-pocket validation results.

No production code, schemas, thresholds, tests, or benchmark outputs are changed
by this interpretation.

## 1. Stage 8 Status

All three targets completed Stage 8 with technical success. None passed the
current strict scientific validation gate because strict literature match
acceptance remained blocked by `matching_pocket_missing`, caused by the current
hard overlap/Jaccard admission behavior.

| Target | Class | Technical success | Scientific pass | Fpocket candidates | Rankable geometric matches | Selected result | Best geometric recall | Best geometric precision | Best geometric Jaccard |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| GSK3B / 6AE3 | kinase | yes | no | 83 | 21 | pocket1 | 1.000 | 0.320 | 0.151 |
| DHODH / 6OC0 | enzyme | yes | no | 19 | 4 | pocket2 | 1.000 | 0.160 | 0.160 |
| ADRB2 / 3SN6 | GPCR | yes | no | 106 | 22 | pocket1 | 0.577 | 0.500 | 0.294 |

Stage 8 also confirmed:

- the papers were relevant;
- target-attributed residue evidence was valid;
- structure mapping succeeded;
- selected geometry was resolved;
- final grids were non-empty;
- ligand-coordinate use was `false`;
- ranking scores remained scores, not probabilities.

The Stage 8 failures are therefore not technical failures. They are strict
scientific gate failures under the current admission semantics.

## 2. Stage 9h Policy Eligibility

Stage 9h compared three benchmark-only policies over 208 normalized candidates:

- Baseline Hard-Threshold Admission;
- Recall-Driven Eligibility;
- Multi-Metric Eligibility Framework (MMEF).

| Target | Candidates | Baseline eligible | Recall-driven eligible | MMEF eligible | Baseline strict | Recall strict | MMEF strict | Policy disagreement |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| GSK3B / 6AE3 | 83 | 0 | 4 | 0 | 0 | 0 | 0 | 0.048 |
| DHODH / 6OC0 | 19 | 0 | 1 | 0 | 0 | 0 | 0 | 0.053 |
| ADRB2 / 3SN6 | 106 | 0 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| Total | 208 | 0 | 5 | 0 | 0 | 0 | 0 | 0.034 |

The policy comparison shows that the recall-driven policy is less brittle than
the baseline for the kinase and enzyme targets. However, the current MMEF
configuration admitted no candidates in this pilot, so MMEF has not yet shown
benchmark advantage in its current threshold setting.

## 3. Stage 9i Post-hoc Validation

Stage 9i used post-hoc ligand and known-pocket labels only after production
outputs were frozen.

| Target | Ligand atoms | Ligand resnames | Ligand box coverage | Ligand grid coverage | Alpha-sphere coverage | Known-site residue recall |
|---|---:|---:|---:|---:|---:|---|
| GSK3B / 6AE3 | 44 | 1 | 0.500 | 0.500 | 0.500 | 1.000 |
| DHODH / 6OC0 | 76 | 3 | 0.421 | 0.382 | 0.447 | not supplied |
| ADRB2 / 3SN6 | 27 | 1 | 0.889 | 0.852 | 0.778 | not supplied |

Aggregate Stage 9i metrics:

- completed targets: 3;
- targets with ligand validation available: 3;
- mean ligand box coverage: 0.603;
- mean ligand grid coverage: 0.578;
- top-1 known-pocket recovery rate: 1.000 for targets with known residues
  supplied;
- top-3 known-pocket recovery rate: 1.000 for targets with known residues
  supplied.

Only GSK3B currently has configured known-site residues. DHODH and ADRB2 have
ligand-based retrospective labels but no known-residue benchmark labels.

## 4. Policy Agreement and Disagreement

All policies agree that no candidate satisfies the strict literature-match
criteria. This is consistent with Stage 8 strict acceptance failing for all
three targets.

The policies disagree only in the weaker candidate-admission layer:

- GSK3B: recall-driven admits 4 candidates that baseline and MMEF do not;
- DHODH: recall-driven admits 1 candidate that baseline and MMEF do not;
- ADRB2: all three policies admit 0 candidates.

This disagreement is scientifically useful. It shows that sparse
literature-residue evidence can identify contact-bearing candidates even when
Jaccard remains low. It also shows that the current MMEF configuration may be
too restrictive, or that its thresholds/components are not yet calibrated for
real frozen outputs.

## 5. Ligand Coverage Versus Policy Behavior

Retrospective ligand validation partly supports the concern that strict
admission is too brittle:

- GSK3B selected `pocket1`, recovered all configured known residues, and covered
  half of the ligand atoms by box/grid/alpha-sphere measures, yet strict
  acceptance failed.
- DHODH selected `pocket2`, had measurable ligand coverage, and had one
  recall-driven eligible candidate, yet strict acceptance failed.
- ADRB2 selected `pocket1` and showed strong ligand coverage, especially grid
  coverage of 0.852 and alpha-sphere coverage of 0.778, yet none of the three
  benchmark policies admitted a candidate.

This does not prove that MMEF should become production default. It does show
that ligand-overlapping selected pockets can exist even when strict
literature-overlap criteria fail. The interpretation is that admission,
ranking, and retrospective validation should remain separate layers.

## 6. Limitations

This pilot is too small for policy selection.

Major limitations:

- only three targets are included;
- each protein class has only one example;
- only GSK3B has configured known-site residue labels;
- DHODH includes multiple retrospective ligand/cofactor labels, which may not
  represent one simple small-molecule validation site;
- ADRB2 has strong ligand coverage but no known-residue labels, limiting
  recall-based interpretation;
- frozen Stage 8 outputs still use placeholder literature pocket IDs in some
  normalized evidence records;
- Stage 8 refinement fallback was invoked for all three targets;
- the current MMEF thresholds produced zero eligible candidates, so MMEF has
  not yet demonstrated improvement;
- ligand coverage metrics are retrospective and cannot validate causality in
  production ranking.

## 7. Why MMEF Must Not Become Default Yet

MMEF should not become the production default from this pilot.

Reasons:

- MMEF admitted 0 candidates across all three targets;
- the only policy that recovered additional eligible candidates was
  recall-driven eligibility;
- the benchmark has insufficient protein-class diversity;
- ligand and known-pocket labels were post-hoc and cannot be used to tune a
  production policy from three examples;
- the current results identify a policy-calibration question, not a resolved
  default policy;
- promoting MMEF now would risk overfitting to diagnostic artifacts rather than
  improving target-independent performance.

The correct conclusion is that MMEF remains a benchmark hypothesis. It should be
evaluated against more targets and compared against baseline and recall-driven
policies before any production promotion.

## 8. Recommended Benchmark Expansion

The next benchmark should expand to 6-12 proteins before changing production
defaults.

Recommended minimum expansion:

| Class | Recommended examples | Reason |
|---|---:|---|
| Kinase ATP-site pockets | 2 | Tests sparse hinge/contact residue evidence and large Fpocket cavities |
| Enzyme/cofactor pockets | 2 | Tests ligands, cofactors, and mixed binding-site descriptions |
| GPCR orthosteric pockets | 2 | Tests membrane proteins and ligand-heavy validation |
| Protease active-site pockets | 1-2 | Tests catalytic residues versus ligand-binding residues |
| Allosteric pockets | 1-2 | Tests sparse and distal residue evidence |
| Multimer/interface pockets | 1-2 | Tests chain ambiguity and interface resolution |

For each target, freeze the same layers:

1. Stage 8 production-style diagnostic output;
2. Stage 9h policy comparison output;
3. Stage 9i retrospective ligand and known-pocket validation output.

Then compare:

- strict acceptance counts;
- rankable/contact-bearing counts;
- top-1 and top-3 known-pocket recovery;
- ligand box/grid/alpha-sphere coverage;
- false-positive behavior;
- ambiguity and provenance completeness;
- per-class policy disagreement.

Only after that expansion should the project decide whether:

- Baseline remains the default;
- recall-driven eligibility becomes an optional benchmark policy;
- MMEF thresholds need recalibration;
- MMEF should remain benchmark-only;
- MMEF is strong enough to become an optional or default production admission
  layer.

## Conclusion

The three-target pilot validates the diagnostic architecture: frozen production
outputs can be compared against policy evaluators and retrospective validation
without contaminating production ranking.

The scientific result is cautious but useful. Strict hard-threshold acceptance
appears brittle for sparse literature evidence. Recall-driven eligibility finds
additional plausible candidates in two targets. Current MMEF, as configured,
does not yet improve eligibility. Retrospective ligand coverage shows that
selected pockets can overlap known ligand geometry even when strict admission
fails.

The next step is benchmark expansion, not policy promotion.
