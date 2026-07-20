from __future__ import annotations

from collections import defaultdict

from binding_pocket.models import ParsedStructure, ResidueMappingRecord, ResidueMention


def map_literature_residues(
    mentions: list[ResidueMention],
    structure: ParsedStructure,
) -> list[ResidueMappingRecord]:
    by_name_number = defaultdict(list)
    by_number = defaultdict(list)
    for residue in structure.residues:
        by_name_number[(residue.residue_name, residue.residue_number)].append(residue)
        by_number[residue.residue_number].append(residue)

    records: list[ResidueMappingRecord] = []
    for mention in mentions:
        source_notation = mention.source_notation or f"{mention.residue_name}{mention.residue_number}"
        exact = by_name_number.get((mention.residue_name, mention.residue_number), [])
        if mention.chain_id:
            exact = [residue for residue in exact if residue.chain_id == mention.chain_id]

        if len(exact) == 1:
            residue = exact[0]
            records.append(
                ResidueMappingRecord(
                    source_notation=source_notation,
                    source_evidence=mention.evidence,
                    mapped_chain=residue.chain_id,
                    mapped_residue_name=residue.residue_name,
                    mapped_residue_number=residue.residue_number,
                    mapping_method="exact_name_number_chain" if mention.chain_id else "exact_name_number",
                    mapping_confidence=0.98 if mention.chain_id else 0.9,
                )
            )
            continue

        if len(exact) > 1:
            chains = ", ".join(sorted({residue.chain_id for residue in exact}))
            residue = exact[0]
            records.append(
                ResidueMappingRecord(
                    source_notation=source_notation,
                    source_evidence=mention.evidence,
                    mapped_chain=None,
                    mapped_residue_name=residue.residue_name,
                    mapped_residue_number=residue.residue_number,
                    mapping_method="exact_name_number_multi_chain",
                    mapping_confidence=0.55,
                    ambiguity=f"Residue exists on multiple chains: {chains}",
                    unmatched_reason="ambiguous_chain",
                )
            )
            continue

        same_number = by_number.get(mention.residue_number, [])
        if same_number:
            names = ", ".join(sorted({residue.residue_name for residue in same_number}))
            records.append(
                ResidueMappingRecord(
                    source_notation=source_notation,
                    source_evidence=mention.evidence,
                    mapped_chain=None,
                    mapped_residue_name=None,
                    mapped_residue_number=mention.residue_number,
                    mapping_method="number_only_conflict",
                    mapping_confidence=0.2,
                    ambiguity=f"Residue number exists with different names: {names}",
                    unmatched_reason="residue_name_mismatch",
                )
            )
            continue

        records.append(
            ResidueMappingRecord(
                source_notation=source_notation,
                source_evidence=mention.evidence,
                mapped_chain=None,
                mapped_residue_name=None,
                mapped_residue_number=None,
                mapping_method="not_found",
                mapping_confidence=0.0,
                unmatched_reason="not_present_in_structure",
            )
        )

    return records


def mapped_literature_keys(records: list[ResidueMappingRecord]) -> set[tuple[str, int]]:
    return {
        (record.mapped_residue_name, record.mapped_residue_number)
        for record in records
        if record.mapped_residue_name is not None and record.mapped_residue_number is not None
    }
