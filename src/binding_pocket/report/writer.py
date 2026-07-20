from __future__ import annotations

from binding_pocket.models import (
    CandidatePocket,
    ParsedStructure,
    RejectedResidue,
    ResidueMappingRecord,
    ResidueMention,
)


def build_report(
    target: str,
    structure: ParsedStructure,
    extracted_residues: list[ResidueMention],
    rejected_residues: list[RejectedResidue],
    mapping_records: list[ResidueMappingRecord],
    pockets: list[CandidatePocket],
    paper_summaries: list[dict[str, object]],
    merged_candidates_considered: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    unmatched = [record for record in mapping_records if record.unmatched_reason]
    selected = pockets[0].component_ids if pockets else []
    return {
        "target": target,
        "pdb_id": structure.pdb_id,
        "chains": structure.chains,
        "extracted_residue_count": len(extracted_residues) + len(rejected_residues),
        "retained_target_residue_count": len(extracted_residues),
        "mapped_residue_count": len(mapping_records) - len(unmatched),
        "unmatched_residues": [record.model_dump() for record in unmatched],
        "merged_candidates_considered": merged_candidates_considered or [],
        "selected_pocket_components": selected,
        "paper_summaries": paper_summaries,
        "literature_residues": [
            mention.model_dump() for mention in extracted_residues
        ],
        "rejected_residues": [
            residue.model_dump() for residue in rejected_residues
        ],
        "residue_mapping_table": [
            record.model_dump() for record in mapping_records
        ],
        "ranked_pockets": [pocket.to_row() for pocket in pockets],
    }
