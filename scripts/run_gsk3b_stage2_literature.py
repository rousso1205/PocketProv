"""Run Stage 2 GSK3B literature validation from Stage 1 StructuredArticle JSON."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pydantic import BaseModel, Field, ValidationError  # noqa: E402

from pocket_platform.config import AppSettings  # noqa: E402
from pocket_platform.exceptions import (  # noqa: E402
    LLMConnectionError,
    LLMResponseError,
    LLMServiceUnavailableError,
    LLMTimeoutError,
    MalformedLLMResponseError,
    PocketPlatformError,
)
from pocket_platform.jobs.artifacts import (  # noqa: E402
    add_artifact_to_manifest,
    atomic_write_bytes,
    create_file_artifact,
    sha256_bytes,
)
from pocket_platform.jobs.manager import JobManager  # noqa: E402
from pocket_platform.literature.extraction import LiteraturePocketExtractor  # noqa: E402
from pocket_platform.literature.refinement import (  # noqa: E402
    LiteratureRefinementStage,
    RefinementChange,
)
from pocket_platform.literature.relevance import PaperRelevanceClassifier  # noqa: E402
from pocket_platform.literature.residue_candidates import (  # noqa: E402
    ResidueCandidate,
    discover_residue_candidates,
)
from pocket_platform.literature.residue_filter import (  # noqa: E402
    ResidueFilterResult,
    filter_extracted_residues,
)
from pocket_platform.literature.target_attribution import ClauseTargetAttributor  # noqa: E402
from pocket_platform.llm.base import LLMClient  # noqa: E402
from pocket_platform.llm.ollama_client import OllamaClient  # noqa: E402
from pocket_platform.schemas.common import FileArtifact, WarningRecord  # noqa: E402
from pocket_platform.schemas.literature import (  # noqa: E402
    ExtractedLiteraturePocket,
    ExtractedResidueMention,
    LiteratureExtractionResult,
    LiteratureRefinementResult,
    PaperRelevance,
    StructuredArticle,
)

DEFAULT_STRUCTURED_ARTICLE = Path(
    "data/validation/gsk3b/reports/stage1/structured_article.json"
)
DEFAULT_REPORT_DIR = Path("data/validation/gsk3b/reports/stage2")
TARGET_NAME = "Glycogen synthase kinase-3 beta"
GENE_SYMBOL = "GSK3B"
UNIPROT_ACCESSION = "P49841"
TARGET_ALIASES = [GENE_SYMBOL, UNIPROT_ACCESSION, "GSK-3 beta", "GSK-3β", "GSK3 beta"]
EXPECTED_VALID_RESIDUES = (
    "Asn64",
    "Lys85",
    "Val110",
    "Asp133",
    "Val135",
    "Leu188",
    "Cys199",
    "Gly262",
)
ARTIFACT_NOTATIONS = ("His6", "P21", "C-2", "C-3", "C-4'", "C-7", "N-1")
EXPECTED_RECALL_THRESHOLD = 0.75
RETAINED_PRECISION_THRESHOLD = 0.80


Stage2FailureKind = Literal[
    "malformed_article_input",
    "ollama_unavailable",
    "invalid_relevance_json",
    "irrelevant_article",
    "extraction_schema_failure",
    "filtering_failure",
    "attribution_failure",
    "refinement_failure",
]


class Stage2ValidationError(PocketPlatformError):
    """Typed Stage 2 validation failure with a stable category."""

    def __init__(self, failure_kind: Stage2FailureKind, message: str) -> None:
        self.failure_kind = failure_kind
        super().__init__(f"{failure_kind}: {message}")


class Stage2ValidationResult(BaseModel):
    """User-facing Stage 2 validation outputs."""

    job_id: str
    stage_passed: bool
    technical_execution_passed: bool
    scientific_validation_passed: bool
    report_directory: Path
    outputs: dict[str, Path] = Field(default_factory=dict)
    warnings: list[WarningRecord] = Field(default_factory=list)


class Stage2ScientificValidation(BaseModel):
    """GSK3B Stage 2 benchmark validation metrics computed after outputs freeze."""

    technical_execution_passed: bool = False
    scientific_validation_passed: bool = False
    expected_residue_recall: float = 0.0
    retained_residue_precision: float = 0.0
    comparison_attribution_accuracy: float = 0.0
    evidence_provenance_completeness: float = 0.0
    accepted_to_pocket_assignment_completeness: float = 0.0
    conflict_count: int = 0
    unassigned_accepted_mention_count: int = 0
    final_accepted_candidate_ids: list[str] = Field(default_factory=list)
    final_accepted_source_notations: list[str] = Field(default_factory=list)
    final_accepted_source_sections: list[str] = Field(default_factory=list)
    failed_checks: list[str] = Field(default_factory=list)


class Stage2RefinementPolicyAudit(BaseModel):
    """Audit record for explicit Stage 2 refinement fallback policy decisions."""

    refinement_stage_status: str = "not_run"
    refinement_output_usable: bool = False
    fallback_policy_invoked: bool = False
    fallback_policy_name: str | None = None
    fallback_reason: str | None = None
    fallback_source_stage: str | None = None
    preserved_candidate_ids: list[str] = Field(default_factory=list)
    preserved_pocket_ids: list[str] = Field(default_factory=list)
    accepted_count_before_refinement: int = 0
    accepted_count_after_refinement: int = 0
    rejected_state_preserved: bool = False


class Stage2State(BaseModel):
    """Partial Stage 2 state preserved across sequential validation stages."""

    article: StructuredArticle
    residue_candidates: list[ResidueCandidate] = Field(default_factory=list)
    relevance: PaperRelevance | None = None
    extraction: LiteratureExtractionResult | None = None
    filtering: ResidueFilterResult | None = None
    attribution: LiteratureRefinementResult | None = None
    refinement: LiteratureRefinementResult | None = None
    change_log: list[RefinementChange] = Field(default_factory=list)
    validation: Stage2ScientificValidation = Field(default_factory=Stage2ScientificValidation)
    refinement_policy: Stage2RefinementPolicyAudit = Field(
        default_factory=Stage2RefinementPolicyAudit
    )
    warnings: list[WarningRecord] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


def run_stage2_gsk3b_literature(
    *,
    structured_article_path: Path = DEFAULT_STRUCTURED_ARTICLE,
    report_directory: Path = DEFAULT_REPORT_DIR,
    settings: AppSettings | None = None,
    llm_client: LLMClient | None = None,
) -> Stage2ValidationResult:
    """Run Stage 2 literature-only validation and write auditable report files."""

    resolved_settings = settings or AppSettings()
    manager = JobManager(resolved_settings)
    workspace = manager.create_job()
    article_artifact = _register_structured_article(
        workspace_job_directory=workspace.job_directory,
        structured_article_path=structured_article_path,
    )
    article = _load_structured_article(structured_article_path)
    residue_candidates = discover_residue_candidates(article)
    state = Stage2State(article=article, residue_candidates=residue_candidates)
    report_directory.mkdir(parents=True, exist_ok=True)
    _write_json(
        report_directory / "residue_candidates.json",
        [item.model_dump(mode="json") for item in residue_candidates],
    )
    client = llm_client or OllamaClient(resolved_settings.llm)

    try:
        relevance = _classify_relevance(article, client, resolved_settings)
        state.relevance = relevance
        _write_json(report_directory / "relevance.json", relevance.model_dump(mode="json"))
        if not relevance.is_relevant:
            _write_stage2_summary(report_directory, state, stage_passed=False)
            raise Stage2ValidationError(
                "irrelevant_article",
                "paper relevance classifier marked the article irrelevant",
            )

        extraction = _extract_initial(article, relevance, client, resolved_settings)
        state.extraction = extraction
        _write_json(
            report_directory / "initial_extraction.json",
            extraction.model_dump(mode="json"),
        )

        filtering = _filter_mentions(extraction)
        state.filtering = filtering
        _write_json(
            report_directory / "filtered_mentions.json",
            {
                "retained_mentions": [
                    item.model_dump(mode="json") for item in filtering.retained_mentions
                ],
                "rejected_mentions": [
                    item.model_dump(mode="json") for item in filtering.rejected_mentions
                ],
            },
        )

        attribution = _attribute_targets(extraction, client, resolved_settings)
        state.attribution = attribution
        _write_json(
            report_directory / "target_attribution.json",
            attribution.model_dump(mode="json"),
        )

        refinement_stage = LiteratureRefinementStage(
            llm_client=client,
            settings=resolved_settings.llm,
        )
        refinement = _refine_literature(
            article=article,
            extraction=extraction,
            attribution=attribution,
            refinement_stage=refinement_stage,
        )
        refinement, policy_audit = _apply_stage2_refinement_policy(
            llm_refinement=refinement,
            extraction=extraction,
            attribution=attribution,
        )
        state.refinement = refinement
        state.refinement_policy = policy_audit
        state.change_log = refinement_stage.change_log
        _write_json(
            report_directory / "refined_literature_pockets.json",
            refinement.model_dump(mode="json"),
        )
        _write_json(
            report_directory / "change_log.json",
            [item.model_dump(mode="json") for item in refinement_stage.change_log],
        )
        state.validation = _evaluate_stage2_science(state, technical_execution_passed=True)
        stage_passed = state.validation.scientific_validation_passed
        _write_stage2_summary(report_directory, state, stage_passed=stage_passed)
    except Stage2ValidationError:
        _write_stage2_summary(report_directory, state, stage_passed=False)
        raise
    except (LLMConnectionError, LLMTimeoutError, LLMServiceUnavailableError) as error:
        _write_stage2_summary(report_directory, state, stage_passed=False)
        raise Stage2ValidationError("ollama_unavailable", str(error)) from error
    except LLMResponseError as error:
        _write_stage2_summary(report_directory, state, stage_passed=False)
        raise Stage2ValidationError("invalid_relevance_json", str(error)) from error

    _record_report_outputs(
        job_directory=workspace.job_directory,
        article_artifact=article_artifact,
        report_directory=report_directory,
    )
    return Stage2ValidationResult(
        job_id=workspace.job_id,
        stage_passed=stage_passed,
        technical_execution_passed=state.validation.technical_execution_passed,
        scientific_validation_passed=state.validation.scientific_validation_passed,
        report_directory=report_directory,
        outputs=_expected_outputs(report_directory),
        warnings=state.warnings,
    )


def _register_structured_article(
    *,
    workspace_job_directory: Path,
    structured_article_path: Path,
) -> FileArtifact:
    content = structured_article_path.read_bytes()
    destination = workspace_job_directory / "literature" / structured_article_path.name
    atomic_write_bytes(destination, content)
    artifact = create_file_artifact(
        job_directory=workspace_job_directory,
        saved_path=destination,
        artifact_type="structured_article_json",
        provenance="GSK3B Stage 2 validation input from Stage 1 StructuredArticle JSON",
        artifact_id="validation:gsk3b:stage1:structured_article",
        sha256=sha256_bytes(content),
        generated_by="scripts.run_gsk3b_stage2_literature",
    )
    add_artifact_to_manifest(workspace_job_directory, artifact)
    return artifact


def _load_structured_article(path: Path) -> StructuredArticle:
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
        return StructuredArticle.model_validate(parsed)
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        raise Stage2ValidationError("malformed_article_input", str(error)) from error


def _classify_relevance(
    article: StructuredArticle,
    client: LLMClient,
    settings: AppSettings,
) -> PaperRelevance:
    try:
        return PaperRelevanceClassifier(llm_client=client, settings=settings.llm).classify(
            requested_target=TARGET_NAME,
            gene_symbol=GENE_SYMBOL,
            uniprot_id=UNIPROT_ACCESSION,
            article=article,
        )
    except MalformedLLMResponseError as error:
        raise Stage2ValidationError("invalid_relevance_json", str(error)) from error


def _extract_initial(
    article: StructuredArticle,
    relevance: PaperRelevance,
    client: LLMClient,
    settings: AppSettings,
) -> LiteratureExtractionResult:
    try:
        return LiteraturePocketExtractor(llm_client=client, settings=settings.llm).extract(
            requested_target=TARGET_NAME,
            article=article,
            relevance=relevance,
        )
    except MalformedLLMResponseError as error:
        raise Stage2ValidationError("extraction_schema_failure", str(error)) from error


def _filter_mentions(extraction: LiteratureExtractionResult) -> ResidueFilterResult:
    try:
        return filter_extracted_residues(extraction)
    except Exception as error:
        raise Stage2ValidationError("filtering_failure", str(error)) from error


def _attribute_targets(
    extraction: LiteratureExtractionResult,
    client: LLMClient,
    settings: AppSettings,
) -> LiteratureRefinementResult:
    try:
        return ClauseTargetAttributor(
            requested_target=TARGET_NAME,
            target_aliases=TARGET_ALIASES,
            settings=settings.llm,
            llm_client=client,
        ).attribute_extraction(extraction)
    except Exception as error:
        raise Stage2ValidationError("attribution_failure", str(error)) from error


def _refine_literature(
    *,
    article: StructuredArticle,
    extraction: LiteratureExtractionResult,
    attribution: LiteratureRefinementResult,
    refinement_stage: LiteratureRefinementStage,
) -> LiteratureRefinementResult:
    try:
        return refinement_stage.refine(
            requested_target=TARGET_NAME,
            article=article,
            extraction=extraction,
            accepted_mentions=attribution.accepted_mentions,
            rejected_mentions=attribution.rejected_mentions,
            target_aliases=TARGET_ALIASES,
        )
    except MalformedLLMResponseError as error:
        raise Stage2ValidationError("refinement_failure", str(error)) from error


def _apply_stage2_refinement_policy(
    *,
    llm_refinement: LiteratureRefinementResult,
    extraction: LiteratureExtractionResult,
    attribution: LiteratureRefinementResult,
) -> tuple[LiteratureRefinementResult, Stage2RefinementPolicyAudit]:
    """Apply the explicit Stage 2 deterministic fallback policy when needed."""

    usable, fallback_reason = _llm_refinement_usable(llm_refinement, attribution)
    audit = Stage2RefinementPolicyAudit(
        refinement_stage_status="completed",
        refinement_output_usable=usable,
        fallback_policy_invoked=not usable,
        fallback_policy_name=(
            "stage2_target_attribution_preservation" if not usable else None
        ),
        fallback_reason=None if usable else fallback_reason,
        fallback_source_stage=None if usable else "target_attribution_and_initial_extraction",
        accepted_count_before_refinement=len(attribution.accepted_mentions),
        accepted_count_after_refinement=len(llm_refinement.accepted_mentions),
        rejected_state_preserved=(
            [item.model_dump_json() for item in llm_refinement.rejected_mentions]
            == [item.model_dump_json() for item in attribution.rejected_mentions]
        ),
    )
    if usable:
        audit.preserved_candidate_ids = [
            item.mention_id for item in llm_refinement.accepted_mentions
        ]
        audit.preserved_pocket_ids = [
            pocket.pocket_id for pocket in llm_refinement.literature_pockets
        ]
        return llm_refinement, audit

    fallback = _build_stage2_deterministic_refinement_fallback(
        extraction=extraction,
        attribution=attribution,
    )
    audit.accepted_count_after_refinement = len(fallback.accepted_mentions)
    audit.rejected_state_preserved = (
        [item.model_dump_json() for item in fallback.rejected_mentions]
        == [item.model_dump_json() for item in attribution.rejected_mentions]
    )
    audit.preserved_candidate_ids = [item.mention_id for item in fallback.accepted_mentions]
    audit.preserved_pocket_ids = [pocket.pocket_id for pocket in fallback.literature_pockets]
    return fallback, audit


def _llm_refinement_usable(
    refinement: LiteratureRefinementResult,
    attribution: LiteratureRefinementResult,
) -> tuple[bool, str | None]:
    accepted_ids = {item.mention_id for item in refinement.accepted_mentions}
    trusted_ids = {item.mention_id for item in attribution.accepted_mentions}
    rejected_ids = _rejected_candidate_ids(attribution)
    if not accepted_ids:
        return False, "no_valid_candidate_assignments"
    if accepted_ids - trusted_ids:
        return False, "invented_candidate_ids"
    if accepted_ids & rejected_ids:
        return False, "comparison_target_conflict"
    assigned_ids = {
        mention.mention_id
        for pocket in refinement.literature_pockets
        for mention in pocket.residue_mentions
    }
    if not assigned_ids:
        return False, "empty_pocket_membership"
    if assigned_ids - accepted_ids:
        return False, "invented_candidate_ids"
    if accepted_ids - assigned_ids:
        return False, "empty_pocket_membership"
    return True, None


def _build_stage2_deterministic_refinement_fallback(
    *,
    extraction: LiteratureExtractionResult,
    attribution: LiteratureRefinementResult,
) -> LiteratureRefinementResult:
    accepted_by_id = {item.mention_id: item for item in attribution.accepted_mentions}
    rejected_ids = _rejected_candidate_ids(attribution)
    accepted_ids = [
        mention_id
        for mention_id in accepted_by_id
        if mention_id.startswith("candidate-") and mention_id not in rejected_ids
    ]
    accepted_id_set = set(accepted_ids)
    pockets = _fallback_pockets_from_extraction(
        extraction=extraction,
        accepted_by_id=accepted_by_id,
        accepted_ids=accepted_id_set,
    )
    if not pockets and accepted_ids:
        pockets = [_generic_fallback_pocket(accepted_by_id, accepted_ids)]
    return LiteratureRefinementResult(
        article_id=attribution.article_id,
        requested_target=attribution.requested_target,
        target_aliases=attribution.target_aliases,
        accepted_mentions=[accepted_by_id[mention_id] for mention_id in accepted_ids],
        rejected_mentions=list(attribution.rejected_mentions),
        literature_pockets=pockets,
    )


def _fallback_pockets_from_extraction(
    *,
    extraction: LiteratureExtractionResult,
    accepted_by_id: dict[str, ExtractedResidueMention],
    accepted_ids: set[str],
) -> list[ExtractedLiteraturePocket]:
    pockets: list[ExtractedLiteraturePocket] = []
    for pocket in extraction.pockets:
        mention_ids = [
            mention.mention_id
            for mention in pocket.residue_mentions
            if mention.mention_id in accepted_ids
        ]
        if not mention_ids:
            continue
        pockets.append(
            pocket.model_copy(
                update={
                    "residue_mentions": [
                        accepted_by_id[mention_id] for mention_id in mention_ids
                    ]
                }
            )
        )
    return pockets


def _generic_fallback_pocket(
    accepted_by_id: dict[str, ExtractedResidueMention],
    accepted_ids: list[str],
) -> ExtractedLiteraturePocket:
    accepted_mentions = [accepted_by_id[mention_id] for mention_id in accepted_ids]
    evidence = [accepted_mentions[0].evidence] if accepted_mentions else []
    return ExtractedLiteraturePocket(
        pocket_id="stage2-deterministic-fallback-pocket-1",
        name="Literature-supported binding pocket",
        description=(
            "Deterministic Stage 2 fallback preserving target-attributed "
            "candidate-backed residue evidence."
        ),
        evidence=evidence,
        residue_mentions=accepted_mentions,
    )


def _rejected_candidate_ids(refinement: LiteratureRefinementResult) -> set[str]:
    rejected_ids: set[str] = set()
    for mention in refinement.rejected_mentions:
        rejected_ids.add(mention.mention_id)
        if mention.mention_id.startswith("comparison-"):
            rejected_ids.add(mention.mention_id.removeprefix("comparison-"))
        if mention.mention_id.startswith("rejected-"):
            rejected_ids.add(mention.mention_id.removeprefix("rejected-"))
    return rejected_ids


def _write_stage2_summary(
    report_directory: Path,
    state: Stage2State,
    *,
    stage_passed: bool,
) -> None:
    atomic_write_bytes(
        report_directory / "stage2_summary.md",
        build_stage2_summary(state=state, stage_passed=stage_passed).encode("utf-8"),
    )


def build_stage2_summary(*, state: Stage2State, stage_passed: bool) -> str:
    """Build the deterministic Stage 2 literature-validation audit summary."""

    relevance = state.relevance
    extraction = state.extraction
    filtering = state.filtering
    attribution = state.attribution
    refinement = state.refinement
    retained = refinement.accepted_mentions if refinement else []
    rejected = refinement.rejected_mentions if refinement else []
    comparison_rejected = [
        item for item in rejected if item.reason == "comparison_protein_residue"
    ]
    deterministic_artifact_count = len(filtering.rejected_mentions) if filtering else 0
    candidate_counts = _candidate_counts(state.residue_candidates)
    regression = _target_attribution_regression_passed(attribution)
    validation = state.validation
    policy = state.refinement_policy
    lines = [
        "# GSK3B Stage 2 Literature Validation",
        "",
        f"- Technical execution passed: {'yes' if validation.technical_execution_passed else 'no'}",
        "- Scientific validation passed: "
        f"{'yes' if validation.scientific_validation_passed else 'no'}",
        f"- Stage 2 passed: {'yes' if stage_passed else 'no'}",
        f"- Relevance decision: {_relevance_label(relevance)}",
        f"- Deterministic residue-like candidates: {len(state.residue_candidates)}",
        f"- Protein residue candidates: {candidate_counts.get('protein_residue_candidate', 0)}",
        f"- Artifact-like candidates: {_artifact_like_candidate_count(candidate_counts)}",
        f"- Initially extracted pockets: {len(extraction.pockets) if extraction else 0}",
        f"- Initial residue mentions: {_initial_mention_count(extraction)}",
        f"- Deterministic artifacts rejected: {deterministic_artifact_count}",
        f"- Comparison-target residues rejected: {len(comparison_rejected)}",
        f"- Target-attribution regression: {'passed' if regression else 'failed'}",
        f"- Expected residue recall: {validation.expected_residue_recall:.3f}",
        f"- Retained residue precision: {validation.retained_residue_precision:.3f}",
        f"- Evidence provenance completeness: {validation.evidence_provenance_completeness:.3f}",
        "- Accepted-to-pocket assignment completeness: "
        f"{validation.accepted_to_pocket_assignment_completeness:.3f}",
        f"- Conflict count: {validation.conflict_count}",
        f"- Unassigned accepted mention count: {validation.unassigned_accepted_mention_count}",
        f"- refinement_stage_status: {policy.refinement_stage_status}",
        f"- refinement_output_usable: {'yes' if policy.refinement_output_usable else 'no'}",
        f"- fallback_policy_invoked: {'yes' if policy.fallback_policy_invoked else 'no'}",
        f"- fallback_policy_name: {policy.fallback_policy_name or 'none'}",
        f"- fallback_reason: {policy.fallback_reason or 'none'}",
        f"- fallback_source_stage: {policy.fallback_source_stage or 'none'}",
        "",
        "## Relevance Evidence",
        *(
            _bullet_lines(item.text for item in relevance.evidence)
            if relevance and relevance.evidence
            else ["- None"]
        ),
        "",
        "## Deterministic Candidate Inventory",
        *(
            [
                f"- {item.candidate_id}: {item.candidate_type}; "
                f"{item.source_notation}; section={item.evidence.source_id}"
                for item in state.residue_candidates
            ]
            if state.residue_candidates
            else ["- None"]
        ),
        "",
        "## Final Retained GSK3B Residues",
        *(
            [
                f"- {item.source_notation} ({item.evidence.section_title or 'unknown section'})"
                for item in retained
            ]
            if retained
            else ["- None"]
        ),
        "",
        "## Final Accepted Candidate IDs",
        *(_bullet_lines(validation.final_accepted_candidate_ids) or ["- None"]),
        "",
        "## Final Accepted Source Sections",
        *(_bullet_lines(validation.final_accepted_source_sections) or ["- None"]),
        "",
        "## Final Rejected Residues",
        *(
            [
                f"- {item.source_notation}: {item.reason}; "
                f"target={item.attributed_target or 'unknown'}"
                for item in rejected
            ]
            if rejected
            else ["- None"]
        ),
        "",
        "## Final Literature Pockets",
        *(
            [
                _pocket_summary_line(pocket)
                for pocket in refinement.literature_pockets
            ]
            if refinement
            else ["- None"]
        ),
        "",
        "## Expected Residue Presence Checks",
        *[
            f"- {notation}: {'retained' if _retained(retained, notation) else 'not retained'}"
            for notation in EXPECTED_VALID_RESIDUES
        ],
        "",
        "## Failed Scientific Checks",
        *(_bullet_lines(validation.failed_checks) or ["- None"]),
        "",
        "## Refinement Changes",
        *(
            [
                f"- {item.change_type}: {item.description}"
                for item in state.change_log
            ]
            if state.change_log
            else ["- None"]
        ),
        "",
        "## Warnings",
        *(
            [f"- {warning.code}: {warning.message}" for warning in state.warnings]
            if state.warnings
            else ["- None"]
        ),
        "",
        "No structure parsing, sequence mapping, Fpocket, matching, merging, ranking, "
        "grid generation, ligand-coordinate validation, or scientific summarization occurred.",
    ]
    return "\n".join(lines) + "\n"


def _record_report_outputs(
    *,
    job_directory: Path,
    article_artifact: FileArtifact,
    report_directory: Path,
) -> None:
    for name, path in _expected_outputs(report_directory).items():
        if not path.exists():
            continue
        content = path.read_bytes()
        job_report_path = job_directory / "report" / path.name
        atomic_write_bytes(job_report_path, content)
        artifact = create_file_artifact(
            job_directory=job_directory,
            saved_path=job_report_path,
            artifact_type=f"stage2_{name}",
            provenance=(
                f"GSK3B Stage 2 report copy derived from {article_artifact.artifact_id}"
            ),
            artifact_id=f"validation:gsk3b:stage2:{name}",
            sha256=sha256_bytes(content),
            generated_by="scripts.run_gsk3b_stage2_literature",
        )
        add_artifact_to_manifest(job_directory, artifact)


def _write_json(path: Path, payload: object) -> None:
    atomic_write_bytes(
        path,
        json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"),
    )


def _expected_outputs(report_directory: Path) -> dict[str, Path]:
    return {
        "relevance": report_directory / "relevance.json",
        "residue_candidates": report_directory / "residue_candidates.json",
        "initial_extraction": report_directory / "initial_extraction.json",
        "filtered_mentions": report_directory / "filtered_mentions.json",
        "target_attribution": report_directory / "target_attribution.json",
        "refined_literature_pockets": report_directory / "refined_literature_pockets.json",
        "change_log": report_directory / "change_log.json",
        "summary": report_directory / "stage2_summary.md",
    }


def _target_attribution_regression_passed(
    attribution: LiteratureRefinementResult | None,
) -> bool:
    if attribution is None:
        return False
    accepted = {
        item.source_notation: item.attributed_target
        for item in attribution.accepted_mentions
    }
    rejected = {
        item.source_notation: item.attributed_target
        for item in attribution.rejected_mentions
    }
    return (
        accepted.get("Asn64") == TARGET_NAME
        and rejected.get("Glu64") == "DAPK1"
        and rejected.get("Phe162") == "DAPK1"
    )


def _evaluate_stage2_science(
    state: Stage2State,
    *,
    technical_execution_passed: bool,
) -> Stage2ScientificValidation:
    retained = state.refinement.accepted_mentions if state.refinement else []
    rejected = state.refinement.rejected_mentions if state.refinement else []
    candidate_by_id = {candidate.candidate_id: candidate for candidate in state.residue_candidates}
    accepted_ids = [item.mention_id for item in retained]
    rejected_ids = {item.mention_id for item in rejected}
    accepted_notations = {item.source_notation for item in retained}
    expected_notations = set(EXPECTED_VALID_RESIDUES)
    expected_recall = (
        len(expected_notations & accepted_notations) / len(expected_notations)
        if expected_notations
        else 0.0
    )
    retained_precision = (
        len(expected_notations & accepted_notations) / len(accepted_notations)
        if accepted_notations
        else 0.0
    )
    conflict_count = len(set(accepted_ids) & rejected_ids)
    assigned_ids = {
        mention.mention_id
        for pocket in (state.refinement.literature_pockets if state.refinement else [])
        for mention in pocket.residue_mentions
    }
    unassigned_count = len(set(accepted_ids) - assigned_ids)
    assignment_completeness = (
        (len(set(accepted_ids)) - unassigned_count) / len(set(accepted_ids))
        if accepted_ids
        else 0.0
    )
    provenance_matches = [
        _accepted_matches_candidate(mention, candidate_by_id.get(mention.mention_id))
        for mention in retained
    ]
    provenance_completeness = (
        sum(1 for matched in provenance_matches if matched) / len(provenance_matches)
        if provenance_matches
        else 0.0
    )
    comparison_accuracy = 1.0 if _target_attribution_regression_passed(state.attribution) else 0.0
    failed_checks = _stage2_failed_checks(
        state=state,
        retained=retained,
        accepted_notations=accepted_notations,
        candidate_by_id=candidate_by_id,
        expected_recall=expected_recall,
        retained_precision=retained_precision,
        comparison_accuracy=comparison_accuracy,
        provenance_completeness=provenance_completeness,
        assignment_completeness=assignment_completeness,
        conflict_count=conflict_count,
        unassigned_count=unassigned_count,
    )
    scientific_passed = technical_execution_passed and not failed_checks
    return Stage2ScientificValidation(
        technical_execution_passed=technical_execution_passed,
        scientific_validation_passed=scientific_passed,
        expected_residue_recall=expected_recall,
        retained_residue_precision=retained_precision,
        comparison_attribution_accuracy=comparison_accuracy,
        evidence_provenance_completeness=provenance_completeness,
        accepted_to_pocket_assignment_completeness=assignment_completeness,
        conflict_count=conflict_count,
        unassigned_accepted_mention_count=unassigned_count,
        final_accepted_candidate_ids=accepted_ids,
        final_accepted_source_notations=[item.source_notation for item in retained],
        final_accepted_source_sections=[item.evidence.source_id for item in retained],
        failed_checks=failed_checks,
    )


def _accepted_matches_candidate(
    mention: ExtractedResidueMention,
    candidate: ResidueCandidate | None,
) -> bool:
    return bool(
        candidate
        and candidate.candidate_type == "protein_residue_candidate"
        and candidate.residue == mention.residue
        and candidate.source_notation == mention.source_notation
        and candidate.evidence == mention.evidence
    )


def _stage2_failed_checks(
    *,
    state: Stage2State,
    retained: list[ExtractedResidueMention],
    accepted_notations: set[str],
    candidate_by_id: dict[str, ResidueCandidate],
    expected_recall: float,
    retained_precision: float,
    comparison_accuracy: float,
    provenance_completeness: float,
    assignment_completeness: float,
    conflict_count: int,
    unassigned_count: int,
) -> list[str]:
    failed: list[str] = []
    if not state.relevance or not state.relevance.is_relevant:
        failed.append("relevance_not_true")
    if not state.refinement or not state.refinement.literature_pockets:
        failed.append("no_final_pocket")
    if not retained:
        failed.append("no_final_accepted_protein_residue")
    generic_notations = {"pdb", "residue", "binding site", "unknown"}
    if any(item.source_notation.casefold() in generic_notations for item in retained):
        failed.append("invented_or_generic_accepted_notation")
    if any(item.mention_id not in candidate_by_id for item in retained):
        failed.append("accepted_mention_without_candidate_id")
    if conflict_count:
        failed.append("candidate_both_accepted_and_rejected")
    if unassigned_count:
        failed.append("accepted_mentions_unassigned_to_pockets")
    if state.refinement and retained and all(
        not pocket.residue_mentions for pocket in state.refinement.literature_pockets
    ):
        failed.append("all_final_pockets_empty")
    if expected_recall < EXPECTED_RECALL_THRESHOLD:
        failed.append("expected_residue_recall_below_threshold")
    if retained_precision < RETAINED_PRECISION_THRESHOLD:
        failed.append("retained_residue_precision_below_threshold")
    if comparison_accuracy < 1.0:
        failed.append("comparison_attribution_accuracy_below_one")
    if provenance_completeness < 1.0:
        failed.append("evidence_provenance_incomplete")
    if assignment_completeness < 1.0:
        failed.append("accepted_to_pocket_assignment_incomplete")
    if accepted_notations & set(ARTIFACT_NOTATIONS):
        failed.append("artifact_notation_retained")
    return failed


def _initial_mention_count(extraction: LiteratureExtractionResult | None) -> int:
    if extraction is None:
        return 0
    return sum(len(pocket.residue_mentions) for pocket in extraction.pockets)


def _candidate_counts(candidates: list[ResidueCandidate]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for candidate in candidates:
        counts[candidate.candidate_type] = counts.get(candidate.candidate_type, 0) + 1
    return counts


def _artifact_like_candidate_count(counts: dict[str, int]) -> int:
    return sum(
        count
        for candidate_type, count in counts.items()
        if candidate_type != "protein_residue_candidate"
    )


def _relevance_label(relevance: PaperRelevance | None) -> str:
    if relevance is None:
        return "not run"
    return "relevant" if relevance.is_relevant else "irrelevant"


def _retained(retained: Iterable[object], notation: str) -> bool:
    return any(getattr(item, "source_notation", None) == notation for item in retained)


def _bullet_lines(items: Iterable[str]) -> list[str]:
    return [f"- {item}" for item in items]


def _pocket_summary_line(pocket: ExtractedLiteraturePocket) -> str:
    residues = ", ".join(item.source_notation for item in pocket.residue_mentions) or "none"
    return f"- {pocket.name}: {pocket.description or 'no description'}; residues={residues}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structured-article", type=Path, default=DEFAULT_STRUCTURED_ARTICLE)
    parser.add_argument("--report-directory", type=Path, default=DEFAULT_REPORT_DIR)
    args = parser.parse_args()
    result = run_stage2_gsk3b_literature(
        structured_article_path=args.structured_article,
        report_directory=args.report_directory,
    )
    print(f"Stage 2 literature job: {result.job_id}")
    print(f"Summary: {(result.report_directory / 'stage2_summary.md').as_posix()}")
    print(f"Stage 2 passed: {'yes' if result.stage_passed else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
