# GSK3B Stage 2 Literature Validation

- Technical execution passed: yes
- Scientific validation passed: yes
- Stage 2 passed: yes
- Relevance decision: relevant
- Deterministic residue-like candidates: 37
- Protein residue candidates: 16
- Artifact-like candidates: 21
- Initially extracted pockets: 1
- Initial residue mentions: 16
- Deterministic artifacts rejected: 0
- Comparison-target residues rejected: 2
- Target-attribution regression: passed
- Expected residue recall: 1.000
- Retained residue precision: 0.889
- Evidence provenance completeness: 1.000
- Accepted-to-pocket assignment completeness: 1.000
- Conflict count: 0
- Unassigned accepted mention count: 0
- refinement_stage_status: completed
- refinement_output_usable: no
- fallback_policy_invoked: yes
- fallback_policy_name: stage2_target_attribution_preservation
- fallback_reason: no_valid_candidate_assignments
- fallback_source_stage: target_attribution_and_initial_extraction

## Relevance Evidence
- The N-terminally His6-tagged GSK3b protein was immobilized onto the NTA-coupled surface of the chip, and then 6 different concentrations of morin solution was passed over the chip.
- The hydroxyl group at C-3 of the C ring overlaps with an oxygen atom in the a-phosphate that forms an ionic interaction with Lys85.

## Deterministic Candidate Inventory
- candidate-0001: expression_tag_candidate; His6; section=section-0002
- candidate-0002: expression_tag_candidate; His6; section=section-0002
- candidate-0003: crystallographic_notation_candidate; P21; section=section-0004
- candidate-0004: expression_tag_candidate; His6; section=section-0005
- candidate-0005: expression_tag_candidate; His6; section=section-0005
- candidate-0006: protein_residue_candidate; Ser261; section=section-0006
- candidate-0007: protein_residue_candidate; Gly262; section=section-0006
- candidate-0008: ambiguous_candidate; Fig. 1D; section=section-0006
- candidate-0009: ligand_atom_candidate; C-2; section=section-0007
- candidate-0010: protein_residue_candidate; Val110; section=section-0007
- candidate-0011: protein_residue_candidate; Leu188; section=section-0007
- candidate-0012: protein_residue_candidate; Cys199; section=section-0007
- candidate-0013: ligand_atom_candidate; C-7; section=section-0007
- candidate-0014: protein_residue_candidate; Val135; section=section-0007
- candidate-0015: protein_residue_candidate; Asp133; section=section-0007
- candidate-0016: ambiguous_candidate; Fig. 2C; section=section-0007
- candidate-0017: ligand_atom_candidate; C-3; section=section-0007
- candidate-0018: protein_residue_candidate; Lys85; section=section-0007
- candidate-0019: protein_residue_candidate; Asn64; section=section-0007
- candidate-0020: ligand_atom_candidate; C-4'; section=section-0007
- candidate-0021: protein_residue_candidate; Gly262; section=section-0007
- candidate-0022: ambiguous_candidate; Fig. 2D; section=section-0007
- candidate-0023: ligand_atom_candidate; N-1; section=section-0008
- candidate-0024: ligand_atom_candidate; C-7; section=section-0008
- candidate-0025: protein_residue_candidate; Asp133; section=section-0008
- candidate-0026: protein_residue_candidate; Val135; section=section-0008
- candidate-0027: ambiguous_candidate; Fig. 3A; section=section-0008
- candidate-0028: ambiguous_candidate; 3A; section=section-0008
- candidate-0029: ligand_atom_candidate; C-3; section=section-0008
- candidate-0030: protein_residue_candidate; Lys85; section=section-0008
- candidate-0031: ligand_atom_candidate; C-4; section=section-0008
- candidate-0032: ligand_atom_candidate; C-4'; section=section-0008
- candidate-0033: protein_residue_candidate; Asn64; section=section-0008
- candidate-0034: protein_residue_candidate; Glu64; section=section-0008
- candidate-0035: protein_residue_candidate; Phe162; section=section-0008
- candidate-0036: ambiguous_candidate; Fig. 3B; section=section-0008
- candidate-0037: expression_tag_candidate; His6; section=section-0009

## Final Retained GSK3B Residues
- Ser261 (Structural determination and overall structure)
- Gly262 (Structural determination and overall structure)
- Val110 (Binding of morin)
- Leu188 (Binding of morin)
- Cys199 (Binding of morin)
- Val135 (Binding of morin)
- Asp133 (Binding of morin)
- Lys85 (Binding of morin)
- Asn64 (Binding of morin)
- Gly262 (Binding of morin)
- Asp133 (Structural comparison of morin binding)
- Val135 (Structural comparison of morin binding)
- Lys85 (Structural comparison of morin binding)
- Asn64 (Structural comparison of morin binding)

## Final Accepted Candidate IDs
- candidate-0006
- candidate-0007
- candidate-0010
- candidate-0011
- candidate-0012
- candidate-0014
- candidate-0015
- candidate-0018
- candidate-0019
- candidate-0021
- candidate-0025
- candidate-0026
- candidate-0030
- candidate-0033

## Final Accepted Source Sections
- section-0006
- section-0006
- section-0007
- section-0007
- section-0007
- section-0007
- section-0007
- section-0007
- section-0007
- section-0007
- section-0008
- section-0008
- section-0008
- section-0008

## Final Rejected Residues
- Glu64: comparison_protein_residue; target=DAPK1
- Phe162: comparison_protein_residue; target=DAPK1

## Final Literature Pockets
- literature-supported binding site: Deterministic fallback from exact residue-bearing article evidence after empty LLM extraction for Glycogen synthase kinase-3 beta.; residues=Ser261, Gly262, Val110, Leu188, Cys199, Val135, Asp133, Lys85, Asn64, Gly262, Asp133, Val135, Lys85, Asn64

## Expected Residue Presence Checks
- Asn64: retained
- Lys85: retained
- Val110: retained
- Asp133: retained
- Val135: retained
- Leu188: retained
- Cys199: retained
- Gly262: retained

## Failed Scientific Checks
- None

## Refinement Changes
- residue_added: Added mention of GSK3B residue 123 in the context of the structural comparison and binding affinity.
- pocket_rejected: Pocket P1 was rejected due to insufficient evidence for the structural comparison.
- pocket_rejected: Pocket P2 was rejected due to lack of direct evidence for binding affinity measurements.
- pocket_rejected: Pocket P3 was rejected due to insufficient evidence for the discussion section.

## Warnings
- None

No structure parsing, sequence mapping, Fpocket, matching, merging, ranking, grid generation, ligand-coordinate validation, or scientific summarization occurred.
