import json
import logging

import pytest

from pocket_platform.config import LLMSettings
from pocket_platform.exceptions import MalformedLLMResponseError
from pocket_platform.literature.extraction import LiteraturePocketExtractor
from pocket_platform.llm.fake_client import FakeLLMClient
from pocket_platform.schemas.common import EvidenceSpan
from pocket_platform.schemas.literature import (
    PaperMetadata,
    PaperRelevance,
    StructuredArticle,
    StructuredSection,
)


def article(text: str) -> StructuredArticle:
    return StructuredArticle(
        metadata=PaperMetadata(paper_id="paper-1", title="Pocket article"),
        sections=[
            StructuredSection(
                section_id="section-1",
                title="Results",
                text=text,
                section_type="body",
            )
        ],
        source_artifact_id="grobid:tei:1",
    )


def relevance(*, is_relevant: bool = True) -> PaperRelevance:
    evidence = [
        EvidenceSpan(
            text="GSK3B inhibitor binding involves Lys85.",
            source_id="section-1",
            section_title="Results",
        )
    ]
    return PaperRelevance(
        paper_id="paper-1",
        is_relevant=is_relevant,
        target_matches=is_relevant,
        contains_residue_level_binding_evidence=is_relevant,
        confidence=0.9 if is_relevant else 0.1,
        evidence=evidence if is_relevant else [],
        reason="relevant" if is_relevant else "not relevant",
    )


def extraction_json(
    *,
    pockets: list[dict[str, object]],
    rejected_mentions: list[dict[str, object]] | None = None,
) -> str:
    return json.dumps(
        {
            "article_id": "paper-1",
            "relevance": relevance().model_dump(mode="json"),
            "pockets": pockets,
            "rejected_mentions": rejected_mentions or [],
        }
    )


def pocket(
    *,
    pocket_id: str = "pocket-1",
    name: str = "ATP binding pocket",
    description: str = "type: ATP site; ligands: inhibitor A",
    residues: list[dict[str, object]],
) -> dict[str, object]:
    return {
        "pocket_id": pocket_id,
        "name": name,
        "description": description,
        "evidence": [evidence("GSK3B inhibitor binding involves Lys85.")],
        "residue_mentions": residues,
        "information_type": "literature_supported",
    }


def residue(
    notation: str,
    name: str,
    number: int,
    *,
    chain_id: str | None = None,
    attributed_target: str = "GSK3B",
) -> dict[str, object]:
    return {
        "mention_id": f"mention-{notation}",
        "residue": {
            "residue_name": name,
            "residue_number": number,
            "chain_id": chain_id,
            "insertion_code": None,
            "is_standard_amino_acid": True,
            "non_standard_label": None,
        },
        "source_notation": notation,
        "attributed_target": attributed_target,
        "confidence": 0.86,
        "evidence": evidence(f"{notation} supports inhibitor binding."),
        "pocket_name": "ATP binding pocket",
    }


def rejected(notation: str, reason: str) -> dict[str, object]:
    return {
        "mention_id": f"rejected-{notation}",
        "source_notation": notation,
        "normalized_residue": None,
        "evidence": evidence(f"{notation} was mentioned but is not a protein residue."),
        "reason": reason,
        "attributed_target": None,
    }


def evidence(text: str) -> dict[str, object]:
    return {
        "text": text,
        "source_id": "section-1",
        "section_title": "Results",
        "start_char": None,
        "end_char": None,
    }


def extractor(*responses: str) -> LiteraturePocketExtractor:
    return LiteraturePocketExtractor(
        llm_client=FakeLLMClient(responses),
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    )


def test_one_pocket_with_valid_residues() -> None:
    result = extractor(
        extraction_json(pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])])
    ).extract(
        requested_target="GSK3B",
        article=article("GSK3B inhibitor binding involves Lys85."),
        relevance=relevance(),
    )

    assert len(result.pockets) == 1
    assert result.pockets[0].name == "ATP binding pocket"
    assert result.pockets[0].residue_mentions[0].source_notation == "Lys85"
    assert "ligands: inhibitor A" in (result.pockets[0].description or "")


def test_multiple_distinct_pockets_are_not_merged() -> None:
    result = extractor(
        extraction_json(
            pockets=[
                pocket(
                    pocket_id="pocket-1",
                    name="ATP pocket",
                    residues=[residue("Lys85", "LYS", 85)],
                ),
                pocket(
                    pocket_id="pocket-2",
                    name="Allosteric pocket",
                    residues=[residue("Val135", "VAL", 135)],
                ),
            ]
        )
    ).extract(
        requested_target="GSK3B",
        article=article("Two separate pockets are described."),
        relevance=relevance(),
    )

    assert [item.name for item in result.pockets] == ["ATP pocket", "Allosteric pocket"]


def test_no_pocket_after_relevance_false() -> None:
    fake = FakeLLMClient(["should not be consumed"])
    result = LiteraturePocketExtractor(
        llm_client=fake,
        settings=LLMSettings(provider_name="fake", model_name="fake-model"),
    ).extract(
        requested_target="GSK3B",
        article=article("Unrelated article."),
        relevance=relevance(is_relevant=False),
    )

    assert result.pockets == []
    assert result.rejected_mentions == []


def test_comparison_protein_residue_mentions_preserved() -> None:
    result = extractor(
        extraction_json(
            pockets=[
                pocket(
                    residues=[residue("Glu64", "GLU", 64, attributed_target="DAPK1")]
                )
            ]
        )
    ).extract(
        requested_target="GSK3B",
        article=article("DAPK1 Glu64 is compared with the GSK3B pocket."),
        relevance=relevance(),
    )

    mention = result.pockets[0].residue_mentions[0]
    assert mention.source_notation == "Glu64"
    assert mention.attributed_target == "DAPK1"


def test_his6_p21_and_ligand_atom_notation_are_rejected_or_ignored() -> None:
    result = extractor(
        extraction_json(
            pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])],
            rejected_mentions=[
                rejected("His6", "expression_tag_artifact"),
                rejected("P21", "crystallographic_notation"),
            ],
        )
    ).extract(
        requested_target="GSK3B",
        article=article("His6, P21, C-3 and C-4' appear near Lys85."),
        relevance=relevance(),
    )

    retained = [item.source_notation for item in result.pockets[0].residue_mentions]
    rejected_notations = [item.source_notation for item in result.rejected_mentions]
    assert retained == ["Lys85"]
    assert rejected_notations == ["His6", "P21"]
    assert "C-3" not in retained
    assert "C-4'" not in retained


def test_valid_lys85_asp133_val135_retained() -> None:
    result = extractor(
        extraction_json(
            pockets=[
                pocket(
                    residues=[
                        residue("Lys85", "LYS", 85),
                        residue("Asp133", "ASP", 133),
                        residue("Val135", "VAL", 135),
                    ]
                )
            ]
        )
    ).extract(
        requested_target="GSK3B",
        article=article("Lys85, Asp133 and Val135 contact the inhibitor."),
        relevance=relevance(),
    )

    assert [item.source_notation for item in result.pockets[0].residue_mentions] == [
        "Lys85",
        "Asp133",
        "Val135",
    ]


def test_chain_explicitly_stated_and_absent_chain_remains_null() -> None:
    result = extractor(
        extraction_json(
            pockets=[
                pocket(
                    residues=[
                        residue("A:LYS85", "LYS", 85, chain_id="A"),
                        residue("Asp133", "ASP", 133),
                    ]
                )
            ]
        )
    ).extract(
        requested_target="GSK3B",
        article=article("A:LYS85 and Asp133 contact inhibitor."),
        relevance=relevance(),
    )

    first, second = result.pockets[0].residue_mentions
    assert first.residue.chain_id == "A"
    assert second.residue.chain_id is None


def test_malformed_json_with_successful_repair() -> None:
    repaired = extraction_json(pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])])
    pocket_extractor = extractor("not json", repaired)

    result = pocket_extractor.extract(
        requested_target="GSK3B",
        article=article("Lys85 contacts inhibitor."),
        relevance=relevance(),
    )

    assert result.pockets[0].residue_mentions[0].source_notation == "Lys85"
    assert pocket_extractor.last_invalid_response == "not json"


def test_malformed_json_after_repair_failure() -> None:
    pocket_extractor = extractor("not json", "still not json")

    with pytest.raises(MalformedLLMResponseError):
        pocket_extractor.extract(
            requested_target="GSK3B",
            article=article("Lys85 contacts inhibitor."),
            relevance=relevance(),
        )


def test_malformed_amino_acid_name_rejected_by_validation() -> None:
    bad = residue("Foo85", "FOO", 85)
    pocket_extractor = extractor(
        extraction_json(pockets=[pocket(residues=[bad])]),
        extraction_json(pockets=[pocket(residues=[bad])]),
    )

    with pytest.raises(MalformedLLMResponseError):
        pocket_extractor.extract(
            requested_target="GSK3B",
            article=article("Foo85 is malformed."),
            relevance=relevance(),
        )


def test_no_full_article_leakage_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    secret_text = "FULL CLEANED ARTICLE TEXT Lys85 C-4' A:LYS85 DO NOT LOG"
    pocket_extractor = extractor(
        extraction_json(pockets=[pocket(residues=[residue("Lys85", "LYS", 85)])])
    )

    with caplog.at_level(logging.DEBUG):
        pocket_extractor.extract(
            requested_target="GSK3B",
            article=article(secret_text),
            relevance=relevance(),
        )

    assert secret_text not in caplog.text
