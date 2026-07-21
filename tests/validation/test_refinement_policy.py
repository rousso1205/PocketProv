from pocket_platform.schemas.common import EvidenceSpan, ResidueIdentity
from pocket_platform.schemas.literature import (
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureExtractionResult,
    LiteratureRefinementResult,
    PaperRelevance,
    RejectedResidueMention,
)
from pocket_platform.validation.refinement_policy import (
    apply_refinement_exception_fallback,
    apply_refinement_preservation_policy,
    refinement_output_usable,
)


def test_usable_refinement_is_preserved_without_fallback() -> None:
    extraction = extraction_result([mention("candidate-1", "Lys85", "LYS", 85)])
    attribution = refinement_result([mention("candidate-1", "Lys85", "LYS", 85)], [])
    llm = refinement_result(
        [mention("candidate-1", "Lys85", "LYS", 85)],
        [],
        pockets=[pocket("pocket-refined", [mention("candidate-1", "Lys85", "LYS", 85)])],
    )

    result, audit = apply_refinement_preservation_policy(
        llm_refinement=llm,
        extraction=extraction,
        attribution=attribution,
    )

    assert result is llm
    assert audit.refinement_output_usable is True
    assert audit.fallback_policy_invoked is False


def test_unusable_refinement_restores_candidate_backed_attribution() -> None:
    lys = mention("candidate-1", "Lys85", "LYS", 85)
    asp = mention("candidate-2", "Asp133", "ASP", 133)
    rejected = rejected_mention("comparison-candidate-3", "Glu64")
    extraction = extraction_result([lys, asp])
    attribution = refinement_result([lys, asp], [rejected])
    llm = refinement_result([], [rejected], pockets=[])

    result, audit = apply_refinement_preservation_policy(
        llm_refinement=llm,
        extraction=extraction,
        attribution=attribution,
        policy_name="stage8_test_policy",
    )

    assert [item.mention_id for item in result.accepted_mentions] == ["candidate-1", "candidate-2"]
    assert [item.model_dump_json() for item in result.rejected_mentions] == [
        rejected.model_dump_json()
    ]
    assert [item.source_notation for item in result.literature_pockets[0].residue_mentions] == [
        "Lys85",
        "Asp133",
    ]
    assert audit.fallback_policy_invoked is True
    assert audit.fallback_policy_name == "stage8_test_policy"
    assert audit.fallback_reason == "no_valid_candidate_assignments"
    assert audit.rejected_state_preserved is True


def test_exception_fallback_records_timeout_without_llm_output() -> None:
    accepted = mention("candidate-1", "Lys85", "LYS", 85)
    rejected = rejected_mention("comparison-candidate-2", "Glu64")
    extraction = extraction_result([accepted])
    attribution = refinement_result([accepted], [rejected])

    result, audit = apply_refinement_exception_fallback(
        extraction=extraction,
        attribution=attribution,
        refinement_stage_status="failed_timeout",
        fallback_reason="refinement_timeout",
        policy_name="stage8_deterministic_refinement_fallback",
        fallback_source_stage="refinement",
    )

    assert [item.mention_id for item in result.accepted_mentions] == ["candidate-1"]
    assert [item.model_dump_json() for item in result.rejected_mentions] == [
        rejected.model_dump_json()
    ]
    assert audit.refinement_stage_status == "failed_timeout"
    assert audit.refinement_output_usable is False
    assert audit.fallback_policy_invoked is True
    assert audit.fallback_policy_name == "stage8_deterministic_refinement_fallback"
    assert audit.fallback_reason == "refinement_timeout"
    assert audit.fallback_source_stage == "refinement"
    assert audit.rejected_state_preserved is True


def test_invented_candidate_ids_make_refinement_unusable() -> None:
    attribution = refinement_result([mention("candidate-1", "Lys85", "LYS", 85)], [])
    llm = refinement_result(
        [mention("candidate-999", "Val135", "VAL", 135)],
        [],
        pockets=[pocket("pocket-1", [mention("candidate-999", "Val135", "VAL", 135)])],
    )

    usable, reason = refinement_output_usable(llm, attribution)

    assert usable is False
    assert reason == "invented_candidate_ids"


def test_accepted_reference_to_rejected_candidate_is_unusable() -> None:
    accepted = mention("candidate-1", "Lys85", "LYS", 85)
    rejected = rejected_mention("rejected-candidate-1", "Lys85")
    attribution = refinement_result([accepted], [rejected])
    llm = refinement_result([accepted], [rejected], pockets=[pocket("pocket-1", [accepted])])

    usable, reason = refinement_output_usable(llm, attribution)

    assert usable is False
    assert reason == "comparison_target_conflict"


def extraction_result(mentions: list[ExtractedResidueMention]) -> LiteratureExtractionResult:
    return LiteratureExtractionResult(
        article_id="paper-1",
        relevance=PaperRelevance(
            paper_id="paper-1",
            is_relevant=True,
            target_matches=True,
            contains_residue_level_binding_evidence=True,
            confidence=0.9,
            evidence=[evidence("Binding site contains Lys85.")],
        ),
        pockets=[pocket("pocket-1", mentions)],
    )


def refinement_result(
    accepted: list[ExtractedResidueMention],
    rejected: list[RejectedResidueMention],
    *,
    pockets: list[ExtractedLiteraturePocket] | None = None,
) -> LiteratureRefinementResult:
    return LiteratureRefinementResult(
        article_id="paper-1",
        requested_target="Target",
        target_aliases=["TGT"],
        accepted_mentions=accepted,
        rejected_mentions=rejected,
        literature_pockets=pockets or [pocket("pocket-1", accepted)],
    )


def pocket(
    pocket_id: str,
    mentions: list[ExtractedResidueMention],
) -> ExtractedLiteraturePocket:
    return ExtractedLiteraturePocket(
        pocket_id=pocket_id,
        name="Binding pocket",
        evidence=[evidence("Binding site contains Lys85.")],
        residue_mentions=mentions,
    )


def mention(
    mention_id: str,
    notation: str,
    residue_name: str,
    residue_number: int,
) -> ExtractedResidueMention:
    return ExtractedResidueMention(
        mention_id=mention_id,
        residue=ResidueIdentity(residue_name=residue_name, residue_number=residue_number),
        source_notation=notation,
        attributed_target="Target",
        confidence=0.9,
        evidence=evidence(f"{notation} contacts inhibitor."),
    )


def rejected_mention(mention_id: str, notation: str) -> RejectedResidueMention:
    return RejectedResidueMention(
        mention_id=mention_id,
        source_notation=notation,
        evidence=evidence(f"{notation} belongs to comparison protein."),
        reason="comparison_protein_residue",
        attributed_target="OtherProtein",
    )


def evidence(text: str) -> EvidenceSpan:
    return EvidenceSpan(text=text, source_id="section-1", section_title="Results")
