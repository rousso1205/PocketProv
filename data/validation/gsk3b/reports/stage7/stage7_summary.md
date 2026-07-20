# GSK3B Stage 7 Retrospective Ligand Validation

Ligand coordinates were loaded only after pocket ranking and grid generation were frozen. They did not influence candidate detection, matching, ranking, or grid construction.

- Technical execution passed: yes
- Scientific validation passed: yes
- Stage 7 passed: yes
- Selected frozen pocket ID: pocket1
- Ranking score: 0.596044
- Score label: score_not_probability
- Frozen grid checksum: a9f5d922ffacc17153f4e7cd796c5860a10a49f9840d23c5322aa40ec38311d0
- Ligand residue name: MRI
- Ligand residue number: 501
- Ligand chain IDs: A, B
- Ligand heavy-atom count: 44
- Ligand copy count: 2
- Pooled metrics label: pooled_across_equivalent_copies_not_used_for_pass
- Pooled metrics used for scientific pass/fail: no
- Pooled centroid inside box: yes
- Pooled heavy-atom box coverage: 0.500
- Pooled grid coverage by threshold: {'1.5': 0.5, '2.0': 0.5, '3.0': 0.5}
- Pooled mean nearest-grid distance: 10.305826
- Pooled median nearest-grid distance: 8.647051
- Pooled maximum nearest-grid distance: 24.666429
- Pooled alpha-sphere coverage: 0.500
- Pooled centroid-to-grid-centroid distance: 16.024569
- Minimum ligand-to-pocket-atom distance: 3.008605
- Selected pocket chains: A, B
- Equivalent-copy ambiguity: yes
- Corresponding copies: 2
- Validated corresponding copies: 1
- Final Stage 7 reason: validated

Equivalent crystallographic ligand copies were evaluated independently. Pooled metrics were not used for scientific pass/fail.

## Ligand Copies
- Ligand copy: A:MRI:501
  - Chain: A
  - Heavy atoms: 22
  - Centroid inside box: no
  - Box coverage: 0.000
  - Grid coverage: {'1.5': 0.0, '2.0': 0.0, '3.0': 0.0}
  - Alpha-sphere coverage: 0.000
  - Minimum ligand-to-pocket-atom distance: 17.459073
  - Scientific pass: no
- Ligand copy: B:MRI:501
  - Chain: B
  - Heavy atoms: 22
  - Centroid inside box: yes
  - Box coverage: 1.000
  - Grid coverage: {'1.5': 1.0, '2.0': 1.0, '3.0': 1.0}
  - Alpha-sphere coverage: 1.000
  - Minimum ligand-to-pocket-atom distance: 3.008605
  - Scientific pass: yes

## Pairings
- A:MRI:501 -> pocket chain A: corresponding
- A:MRI:501 -> pocket chain B: non_corresponding_equivalent_copy
- B:MRI:501 -> pocket chain A: non_corresponding_equivalent_copy
- B:MRI:501 -> pocket chain B: corresponding

## Failed Checks
- None

No Stage 1-6 output was altered or recalculated. No docking or visualization occurred.
