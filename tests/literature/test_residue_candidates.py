from pocket_platform.literature.residue_candidates import (
    candidate_to_mention,
    discover_residue_candidates,
)
from pocket_platform.schemas.literature import StructuredArticle, StructuredSection


def article(text: str) -> StructuredArticle:
    return StructuredArticle(
        metadata={"paper_id": "paper-1", "title": "Candidate article"},
        sections=[StructuredSection(section_id="section-1", title="Results", text=text)],
        source_artifact_id="grobid:tei:1",
    )


def test_discovers_stable_protein_residue_candidates_in_article_order() -> None:
    candidates = discover_residue_candidates(
        article("Morin binds GSK3B near Lys85, Asp133, and Val135.")
    )

    assert [item.candidate_id for item in candidates] == [
        "candidate-0001",
        "candidate-0002",
        "candidate-0003",
    ]
    assert [item.source_notation for item in candidates] == ["Lys85", "Asp133", "Val135"]
    assert {item.candidate_type for item in candidates} == {"protein_residue_candidate"}
    assert candidates[1].residue is not None
    assert candidates[1].residue.residue_name == "ASP"
    assert candidates[1].residue.residue_number == 133


def test_preserves_explicit_chain_and_insertion_code() -> None:
    candidates = discover_residue_candidates(article("The ligand contacts A:LYS133A."))
    candidate = candidates[0]

    assert candidate.source_notation == "A:LYS133A"
    assert candidate.residue is not None
    assert candidate.residue.chain_id == "A"
    assert candidate.residue.insertion_code == "A"


def test_classifies_artifacts_without_converting_them_to_protein_residues() -> None:
    candidates = discover_residue_candidates(
        article("The His6 tag was removed; P21 and C-4' were noted near the ligand.")
    )

    by_notation = {item.source_notation: item for item in candidates}
    assert by_notation["His6"].candidate_type == "expression_tag_candidate"
    assert by_notation["P21"].candidate_type == "crystallographic_notation_candidate"
    assert by_notation["C-4'"].candidate_type == "ligand_atom_candidate"
    assert all(item.residue is None for item in by_notation.values())


def test_candidate_evidence_preserves_figure_abbreviation_sentence() -> None:
    candidates = discover_residue_candidates(
        article("Morin binds near Lys85 in the ATP pocket (Fig. 2C).")
    )

    assert len(candidates) == 2
    assert candidates[0].source_notation == "Lys85"
    assert candidates[0].evidence.text == "Morin binds near Lys85 in the ATP pocket (Fig. 2C)."


def test_candidate_to_mention_uses_candidate_id_and_evidence_verbatim() -> None:
    candidate = discover_residue_candidates(article("Morin binds near Lys85."))[0]
    mention = candidate_to_mention(candidate, pocket_name="ATP pocket")

    assert mention.mention_id == "candidate-0001"
    assert mention.source_notation == "Lys85"
    assert mention.evidence == candidate.evidence
    assert mention.pocket_name == "ATP pocket"
