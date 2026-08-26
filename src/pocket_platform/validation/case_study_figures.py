"""Publication PyMOL panel export for isolated case studies.

This module writes figure-ready assets only. It does not render images, rerun
scientific stages, inspect ligand data for production decisions, or mutate any
upstream artifact.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from pocket_platform.validation.case_study_config import PublicationCaseStudyConfig

PANEL_FILES = [
    "panel_a_structure.pml",
    "panel_b_literature_structure_correspondence.pml",
    "panel_c_candidate_pockets.pml",
    "panel_d_selected_pocket.pml",
    "panel_e_docking_grid.pml",
    "panel_f_retrospective_validation.pml",
]
CAMERA_PLACEHOLDER = "# CAMERA: set the same camera matrix for panels B-F before rendering."


class CaseStudyFigureExportError(RuntimeError):
    """Raised when publication figure assets cannot be exported."""


class CaseStudyFigureSummary(BaseModel):
    """Summary of exported PyMOL panel assets."""

    target_id: str
    requested_pdb: str
    generated_at: str
    panel_count: int = Field(ge=0)
    evaluable: bool
    selected_pocket_id: str | None = None
    ligand_overlay_available: bool
    warnings: list[str] = Field(default_factory=list)
    output_files: dict[str, str] = Field(default_factory=dict)


class CaseStudyFigureRunResult(BaseModel):
    """Complete publication figure export result."""

    case_study_root: Path
    figures_root: Path
    summary: CaseStudyFigureSummary


def run_case_study_figure_export(
    *,
    config_path: Path,
    generated_at: str | None = None,
    overwrite: bool = False,
) -> CaseStudyFigureRunResult:
    """Write PyMOL-ready panel scripts for the isolated publication case study."""

    config = _load_config(config_path)
    case_root = config_path.parent
    figures_root = case_root / "figures"
    _prepare_output_root(figures_root, overwrite)
    timestamp = generated_at or datetime.now(UTC).replace(microsecond=0).isoformat()

    context = _FigureContext(config=config, case_root=case_root, figures_root=figures_root)
    outputs = {
        "panel_a_structure": "figures/panel_a_structure.pml",
        "panel_b_literature_structure_correspondence": (
            "figures/panel_b_literature_structure_correspondence.pml"
        ),
        "panel_c_candidate_pockets": "figures/panel_c_candidate_pockets.pml",
        "panel_d_selected_pocket": "figures/panel_d_selected_pocket.pml",
        "panel_e_docking_grid": "figures/panel_e_docking_grid.pml",
        "panel_f_retrospective_validation": "figures/panel_f_retrospective_validation.pml",
        "supplementary_mapping_flow": "figures/supplementary_mapping_flow.mmd",
        "supplementary_mapping_notes": "figures/supplementary_mapping_notes.md",
        "figure_asset_summary": "figures/figure_asset_summary.json",
        "README": "figures/README.md",
    }
    _write_text(figures_root / "panel_a_structure.pml", _panel_a(context))
    _write_text(
        figures_root / "panel_b_literature_structure_correspondence.pml",
        _panel_b(context),
    )
    _write_text(figures_root / "panel_c_candidate_pockets.pml", _panel_c(context))
    _write_text(figures_root / "panel_d_selected_pocket.pml", _panel_d(context))
    _write_text(figures_root / "panel_e_docking_grid.pml", _panel_e(context))
    _write_text(figures_root / "panel_f_retrospective_validation.pml", _panel_f(context))
    _write_text(figures_root / "supplementary_mapping_flow.mmd", _supplementary_mapping_flow())
    _write_text(figures_root / "supplementary_mapping_notes.md", _supplementary_mapping_notes())

    warnings = _figure_warnings(context)
    summary = CaseStudyFigureSummary(
        target_id=config.case_study_id,
        requested_pdb=config.requested_pdb,
        generated_at=timestamp,
        panel_count=len(PANEL_FILES),
        evaluable=not warnings,
        selected_pocket_id=context.selected_pocket_id,
        ligand_overlay_available=bool(context.validation_reference),
        warnings=warnings,
        output_files=outputs,
    )
    _write_json(figures_root / "figure_asset_summary.json", summary)
    _write_text(figures_root / "README.md", _readme(summary))
    return CaseStudyFigureRunResult(
        case_study_root=case_root,
        figures_root=figures_root,
        summary=summary,
    )


class _FigureContext:
    def __init__(
        self,
        *,
        config: PublicationCaseStudyConfig,
        case_root: Path,
        figures_root: Path,
    ) -> None:
        self.config = config
        self.case_root = case_root
        self.figures_root = figures_root
        self.mapping = _load_json(case_root / "mapping" / "residue_mapping.json")
        self.fpocket = _load_json(case_root / "fpocket" / "fpocket_candidates.json")
        self.ranking = _load_json(case_root / "ranking" / "ranking_summary.json")
        self.grid = _load_json(case_root / "grid" / "grid_summary.json")
        self.validation_reference = _load_json(
            case_root / "validation" / "validation_reference.json"
        )

    @property
    def selected_pocket_id(self) -> str | None:
        value = self.ranking.get("selected_pocket_id")
        return value if isinstance(value, str) and value else None

    @property
    def structure_path_for_pml(self) -> str:
        return _relative_path(self.figures_root, self.case_root / self.config.structure_path)

    @property
    def grid_path_for_pml(self) -> str:
        return _relative_path(self.figures_root, self.case_root / "grid" / "grid_points.pdb")


def _panel_a(context: _FigureContext) -> str:
    return _pml_header(context, "Panel A - structure") + "\n".join(
        [
            f"load {context.structure_path_for_pml}, protein",
            "hide everything",
            "show cartoon, protein",
            "color gray80, protein",
            "set cartoon_transparency, 0.0",
            "# Literature evidence and ligand layers are not shown in this overview panel.",
            "",
        ]
    )


def _panel_b(context: _FigureContext) -> str:
    lines = [
        *_pml_header_lines(context, "Panel B - literature-to-structure correspondence"),
        f"load {context.structure_path_for_pml}, protein",
        "hide everything",
        "show cartoon, protein",
        "color gray80, protein",
        "# Literature-supported residue correspondences are shown with mapping status preserved.",
        "# Ambiguous equivalent-chain correspondences are not unique chain assignments.",
    ]
    residue_selectors = _mapped_residue_selectors(context.mapping)
    if residue_selectors:
        selection = " or ".join(residue_selectors)
        lines.extend(
            [
                f"select literature_correspondence, {selection}",
                "show sticks, literature_correspondence",
                "color red, literature_correspondence",
                "label literature_correspondence and name CA, resn + resi",
            ]
        )
    else:
        lines.append("# Literature-to-structure residue correspondences unavailable.")
    lines.extend([CAMERA_PLACEHOLDER, ""])
    return "\n".join(lines)


def _panel_c(context: _FigureContext) -> str:
    candidate_count = len(_list_payload(context.fpocket, "candidates"))
    lines = [
        *_pml_header_lines(context, "Panel C - Fpocket candidates"),
        f"load {context.structure_path_for_pml}, protein",
        "hide everything",
        "show cartoon, protein",
        "color gray80, protein",
        f"# Total Fpocket candidates: {candidate_count}",
    ]
    if context.selected_pocket_id:
        lines.extend(
            [
                f"# Selected candidate highlighted: {context.selected_pocket_id}",
                "# Candidate alpha-sphere files can be loaded here if available.",
                "set sphere_transparency, 0.35",
                "# color purple, all_alpha_spheres",
            ]
        )
    else:
        lines.append("# Selected candidate unavailable.")
    lines.extend([CAMERA_PLACEHOLDER, ""])
    return "\n".join(lines)


def _panel_d(context: _FigureContext) -> str:
    lines = [
        *_pml_header_lines(context, "Panel D - selected pocket"),
        f"load {context.structure_path_for_pml}, protein",
        "hide everything",
        "show cartoon, protein",
        "color gray80, protein",
        f"# Selected pocket: {context.selected_pocket_id or 'unavailable'}",
        "# Selected pocket color: blue transparent surface.",
        "set transparency, 0.45",
        "# show surface, selected_pocket",
        "# color blue, selected_pocket",
        CAMERA_PLACEHOLDER,
        "",
    ]
    return "\n".join(lines)


def _panel_e(context: _FigureContext) -> str:
    lines = [
        *_pml_header_lines(context, "Panel E - docking grid"),
        f"load {context.structure_path_for_pml}, protein",
        "hide everything",
        "show cartoon, protein",
        "color gray80, protein",
    ]
    grid_path = context.case_root / "grid" / "grid_points.pdb"
    if grid_path.exists():
        lines.extend(
            [
                f"load {context.grid_path_for_pml}, grid_points",
                "show spheres, grid_points",
                "color green, grid_points",
                "set sphere_scale, 0.25, grid_points",
            ]
        )
    else:
        lines.append("# Grid points unavailable.")
    lines.extend([CAMERA_PLACEHOLDER, ""])
    return "\n".join(lines)


def _panel_f(context: _FigureContext) -> str:
    lines = [
        *_pml_header_lines(context, "Panel F - retrospective validation"),
        "# Retrospective ligand overlay only. Not production evidence.",
        f"load {context.structure_path_for_pml}, protein",
        "hide everything",
        "show cartoon, protein",
        "color gray80, protein",
    ]
    ligand = context.validation_reference.get("ligand") if context.validation_reference else None
    if isinstance(ligand, dict):
        resn = str(ligand.get("residue_name", "")).strip().upper()
        chain = str(ligand.get("chain_id", "")).strip()
        resi = ligand.get("residue_number")
        if resn and chain and isinstance(resi, int):
            lines.extend(
                [
                    f"select retrospective_ligand, resn {resn} and chain {chain} and resi {resi}",
                    "show sticks, retrospective_ligand",
                    "color magenta, retrospective_ligand",
                    "label retrospective_ligand, resn + resi",
                ]
            )
        else:
            lines.append("# Ligand reference is incomplete; overlay unavailable.")
    else:
        lines.append("# Retrospective ligand metadata unavailable.")
    lines.extend([CAMERA_PLACEHOLDER, ""])
    return "\n".join(lines)


def _pml_header(context: _FigureContext, title: str) -> str:
    return "\n".join(_pml_header_lines(context, title)) + "\n"


def _pml_header_lines(context: _FigureContext, title: str) -> list[str]:
    return [
        f"# {title}",
        f"# Target: {context.config.case_study_id}",
        f"# Structure: {context.config.requested_pdb}",
        "# Generated as publication figure asset only; no scientific inference is performed.",
        "bg_color white",
    ]


def _mapped_residue_selectors(payload: dict[str, Any]) -> list[str]:
    selectors: list[str] = []
    for item in _list_payload(payload, "mappings"):
        status = str(item.get("mapping_status") or item.get("status") or "")
        if status and status not in {"mapped", "ambiguous"}:
            continue
        selectors.extend(_selectors_for_resolved_mapping(item))
        selectors.extend(_selectors_for_candidate_mappings(item))
    return sorted(set(selectors))


def _selectors_for_resolved_mapping(item: dict[str, Any]) -> list[str]:
    residue_number = (
        item.get("mapped_pdb_residue_number")
        or item.get("mapped_residue_number")
        or item.get("residue_number")
    )
    chain_id = item.get("mapped_chain") or item.get("mapped_chain_id") or item.get("chain_id")
    if isinstance(residue_number, int) and isinstance(chain_id, str) and chain_id:
        return [f"(chain {chain_id} and resi {residue_number})"]
    return []


def _selectors_for_candidate_mappings(item: dict[str, Any]) -> list[str]:
    candidate_mappings = item.get("candidate_mappings")
    if not isinstance(candidate_mappings, list):
        return []
    selectors: list[str] = []
    for candidate in candidate_mappings:
        if not isinstance(candidate, dict):
            continue
        residue_number = candidate.get("residue_number")
        chain_id = candidate.get("chain_id")
        if isinstance(residue_number, int) and isinstance(chain_id, str) and chain_id:
            selectors.append(f"(chain {chain_id} and resi {residue_number})")
    return selectors


def _supplementary_mapping_flow() -> str:
    return "\n".join(
        [
            "flowchart TD",
            '    A["Target-attributed literature residues"] --> B["Residue normalization"]',
            '    B --> C["Structure parsing"]',
            '    C --> D["Sequence-aware or documented direct-numbering correspondence"]',
            '    D --> E["Residue identity check"]',
            '    E --> F["Mapped"]',
            '    E --> G["Ambiguous"]',
            '    E --> H["Identity mismatch"]',
            '    E --> I["Structure missing or unmapped"]',
            '    F --> J["Direct structural overlap analysis"]',
            '    G --> K["Preserve compatible candidates without silent chain selection"]',
            '    K --> L["Ambiguity-aware publication matching"]',
            "",
        ]
    )


def _supplementary_mapping_notes() -> str:
    return "\n".join(
        [
            "# Supplementary Residue-Mapping Figure Notes",
            "",
            "This asset documents the residue-mapping procedure used to bridge literature ",
            "evidence and experimental structure coordinates. It is an explanatory figure ",
            "asset only and does not recompute mapping decisions.",
            "",
            "Ambiguous equivalent-chain correspondences should be labelled as ambiguous in ",
            "the final figure. They must not be described as uniquely mapped residues.",
            "",
        ]
    )


def _figure_warnings(context: _FigureContext) -> list[str]:
    warnings: list[str] = []
    if not (context.case_root / context.config.structure_path).exists():
        warnings.append("structure_file_unavailable")
    if not _list_payload(context.mapping, "mappings"):
        warnings.append("mapped_residues_unavailable")
    if not _list_payload(context.fpocket, "candidates"):
        warnings.append("fpocket_candidates_unavailable")
    if not context.selected_pocket_id:
        warnings.append("selected_pocket_unavailable")
    if not (context.case_root / "grid" / "grid_points.pdb").exists():
        warnings.append("grid_points_unavailable")
    if not context.validation_reference:
        warnings.append("retrospective_ligand_reference_unavailable")
    return warnings


def _readme(summary: CaseStudyFigureSummary) -> str:
    lines = [
        "# GSK3B/8VME Publication Figure Assets",
        "",
        "These files are PyMOL-ready scripts for rendering publication panels.",
        "They do not contain rendered images and do not change production outputs.",
        "",
        f"- Target: {summary.target_id}",
        f"- Requested PDB: {summary.requested_pdb}",
        f"- Selected pocket: {summary.selected_pocket_id or 'unavailable'}",
        f"- Ligand overlay: {'available' if summary.ligand_overlay_available else 'unavailable'}",
        "",
        "Retrospective ligand information is validation-only and was not used for ranking.",
        "",
        "## Warnings",
    ]
    lines.extend(f"- {warning}" for warning in summary.warnings or ["None"])
    lines.append("")
    return "\n".join(lines)


def _list_payload(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = payload.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _load_config(path: Path) -> PublicationCaseStudyConfig:
    try:
        return PublicationCaseStudyConfig.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError) as error:
        raise CaseStudyFigureExportError("could not load case-study config") from error


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise CaseStudyFigureExportError(f"could not parse JSON artifact: {path}") from error
    return payload if isinstance(payload, dict) else {}


def _prepare_output_root(path: Path, overwrite: bool) -> None:
    if path.exists() and not overwrite:
        raise CaseStudyFigureExportError(f"figure output directory already exists: {path}")
    if overwrite and path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def _write_json(path: Path, payload: BaseModel | dict[str, Any]) -> None:
    data = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
    _write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def _write_text(path: Path, text: str) -> None:
    if _looks_absolute(text):
        raise CaseStudyFigureExportError("refusing to write absolute paths")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        temporary_path.replace(path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _relative_path(base: Path, target: Path) -> str:
    return os.path.relpath(target, start=base).replace("\\", "/")


def _looks_absolute(value: str) -> bool:
    normalized = value.replace("\\", "/")
    return normalized.startswith("/") or re.search(r"(^|[\s\"'])[A-Za-z]:/", normalized) is not None
