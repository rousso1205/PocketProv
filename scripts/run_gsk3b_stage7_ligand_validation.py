"""Run Stage 7 GSK3B retrospective ligand-validation."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = REPOSITORY_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from pydantic import BaseModel, Field, ValidationError  # noqa: E402

from pocket_platform.exceptions import ArtifactWriteError, PocketPlatformError  # noqa: E402
from pocket_platform.jobs.artifacts import atomic_write_bytes, sha256_bytes  # noqa: E402
from pocket_platform.schemas.common import AtomCoordinate, ResidueIdentity  # noqa: E402
from pocket_platform.schemas.fpocket import AlphaSphere, FpocketCandidate  # noqa: E402
from pocket_platform.structure.residue_utils import (  # noqa: E402
    ION_NAMES,
    MODIFIED_AMINO_ACID_CODES,
    WATER_NAMES,
    centroid,
)

DEFAULT_STRUCTURE_PATH = Path("data/validation/gsk3b/input/6AE3.pdb")
DEFAULT_STAGE5_RANKING = Path("data/validation/gsk3b/reports/stage5/ranking.json")
DEFAULT_STAGE6_SELECTED = Path("data/validation/gsk3b/reports/stage6/selected_ranked_pocket.json")
DEFAULT_STAGE6_GRID_AUDIT = Path("data/validation/gsk3b/reports/stage6/grid_generation_audit.json")
DEFAULT_STAGE6_DOCKING_BOX = Path("data/validation/gsk3b/reports/stage6/docking_box.json")
DEFAULT_STAGE6_GRID_CSV = Path("data/validation/gsk3b/reports/stage6/selected_pocket_grid.csv")
DEFAULT_REPORT_DIR = Path("data/validation/gsk3b/reports/stage7")
EXPECTED_VALIDATION_LIGAND = "MRI"
GRID_COVERAGE_THRESHOLDS = (1.5, 2.0, 3.0)
LIGAND_CONTACT_DISTANCE_ANGSTROM = 4.0
BUFFER_OR_ADDITIVE_NAMES = {"GOL", "SO4", "PO4", "EDO", "PEG", "ACT", "DMS"}
REQUIRED_OUTPUT_NAMES = {
    "frozen_input_manifest.json",
    "ligand_candidate_inventory.json",
    "resolved_ligands.json",
    "ligand_atom_metrics.json",
    "ligand_box_overlap.json",
    "ligand_grid_overlap.json",
    "ligand_alpha_sphere_overlap.json",
    "ligand_pocket_contact.json",
    "ligand_copy_metrics.json",
    "ligand_copy_pairings.json",
    "corresponding_copy_validation.json",
    "pooled_metrics.json",
    "stage7_metrics.json",
    "stage7_summary.md",
}
RETROSPECTIVE_STATEMENT = (
    "Ligand coordinates were loaded only after pocket ranking and grid generation were frozen. "
    "They did not influence candidate detection, matching, ranking, or grid construction."
)


class Stage7ValidationError(PocketPlatformError):
    """Typed Stage 7 validation failure with a stable category."""

    def __init__(self, failure_kind: str, message: str) -> None:
        self.failure_kind = failure_kind
        super().__init__(f"{failure_kind}: {message}")


class LigandAtom(BaseModel):
    """Heavy atom parsed from a hetero ligand record for retrospective validation."""

    atom_name: str
    element: str | None = None
    coordinate: AtomCoordinate
    occupancy: float | None = None
    alternate_location: str | None = None


class LigandCopy(BaseModel):
    """One crystallized ligand residue copy."""

    ligand_id: str
    residue_name: str
    residue_number: int
    chain_id: str | None = None
    insertion_code: str | None = None
    atoms: list[LigandAtom] = Field(default_factory=list)


class LigandInventoryRecord(BaseModel):
    """Inventory row for each hetero compound before validation ligand selection."""

    ligand_id: str
    residue_name: str
    residue_number: int
    chain_id: str | None = None
    heavy_atom_count: int
    atom_names: list[str] = Field(default_factory=list)
    centroid: AtomCoordinate | None = None
    bounding_box: dict[str, float] = Field(default_factory=dict)
    classification_reason: str
    retained: bool


class DockingBox(BaseModel):
    """Frozen Stage 6 docking box."""

    center_x: float
    center_y: float
    center_z: float
    size_x: float
    size_y: float
    size_z: float
    min_x: float
    min_y: float
    min_z: float
    max_x: float
    max_y: float
    max_z: float
    grid_spacing_angstrom: float
    final_grid_point_count: int


class Stage7Metrics(BaseModel):
    """Top-level Stage 7 retrospective validation metrics."""

    technical_execution_passed: bool = False
    scientific_validation_passed: bool = False
    stage_passed: bool = False
    selected_frozen_pocket_id: str | None = None
    ranking_score: float | None = None
    score_label: str = "score_not_probability"
    frozen_grid_checksum: str | None = None
    ligand_residue_name: str | None = None
    ligand_residue_number: int | None = None
    ligand_chain_ids: list[str] = Field(default_factory=list)
    ligand_heavy_atom_count: int = 0
    ligand_copy_count: int = 0
    centroid_inside_box: bool = False
    heavy_atom_box_coverage: float = 0.0
    grid_coverage_by_threshold: dict[str, float] = Field(default_factory=dict)
    mean_nearest_grid_distance: float | None = None
    median_nearest_grid_distance: float | None = None
    maximum_nearest_grid_distance: float | None = None
    alpha_sphere_coverage: float = 0.0
    centroid_to_grid_centroid_distance: float | None = None
    minimum_ligand_to_pocket_atom_distance: float | None = None
    selected_pocket_chains: list[str] = Field(default_factory=list)
    equivalent_copy_ambiguity: bool = False
    pooled_metrics_label: str = "pooled_across_equivalent_copies_not_used_for_pass"
    corresponding_copy_count: int = 0
    validated_corresponding_copy_count: int = 0
    ligand_copy_metrics: dict[str, Any] = Field(default_factory=dict)
    corresponding_copy_validation: dict[str, Any] = Field(default_factory=dict)
    failed_checks: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    retrospective_only_statement: str = RETROSPECTIVE_STATEMENT


class Stage7ValidationResult(BaseModel):
    """User-facing Stage 7 validation outputs."""

    stage_passed: bool
    report_directory: Path
    outputs: dict[str, Path] = Field(default_factory=dict)
    metrics: Stage7Metrics


def run_stage7_gsk3b_ligand_validation(
    *,
    structure_path: Path = DEFAULT_STRUCTURE_PATH,
    ranking_path: Path = DEFAULT_STAGE5_RANKING,
    selected_pocket_path: Path = DEFAULT_STAGE6_SELECTED,
    grid_audit_path: Path = DEFAULT_STAGE6_GRID_AUDIT,
    docking_box_path: Path = DEFAULT_STAGE6_DOCKING_BOX,
    grid_csv_path: Path = DEFAULT_STAGE6_GRID_CSV,
    report_directory: Path = DEFAULT_REPORT_DIR,
    expected_ligand_residue_name: str = EXPECTED_VALIDATION_LIGAND,
) -> Stage7ValidationResult:
    """Validate frozen ranked pocket and grid against crystallized ligand coordinates."""

    _prepare_report_directory(report_directory)
    try:
        frozen_manifest = _frozen_manifest(
            [
                ranking_path,
                selected_pocket_path,
                grid_audit_path,
                docking_box_path,
                grid_csv_path,
            ]
        )
        ranking = _load_json(ranking_path, "missing_stage5_output")
        selected = _load_json(selected_pocket_path, "missing_stage6_output")
        grid_audit = _load_json(grid_audit_path, "missing_stage6_output")
        docking_box = DockingBox.model_validate(
            _load_json(docking_box_path, "missing_stage6_output")
        )
        grid_points = _load_grid_points(grid_csv_path)
        ligand_groups = _parse_hetero_ligands(structure_path)
        inventory = _inventory(ligand_groups)
        resolved = _resolve_ligands(inventory, ligand_groups, expected_ligand_residue_name)
        source_candidates = [
            FpocketCandidate.model_validate(item) for item in selected["source_candidates"]
        ]
        alpha_spheres = [
            sphere for candidate in source_candidates for sphere in candidate.alpha_spheres
        ]
        if not alpha_spheres:
            raise Stage7ValidationError("alpha_spheres_missing", "selected alpha spheres missing")
        pocket_atoms = _resolve_pocket_atoms(structure_path, source_candidates)
        atom_metrics = _ligand_atom_metrics(resolved)
        copy_metrics = _ligand_copy_metrics(
            ligands=resolved,
            docking_box=docking_box,
            grid_points=grid_points,
            alpha_spheres=alpha_spheres,
            pocket_atoms=pocket_atoms,
        )
        pooled_metrics = _pooled_metrics(copy_metrics)
        box_overlap = _box_overlap(copy_metrics, pooled_metrics)
        grid_overlap = _grid_overlap(copy_metrics, pooled_metrics)
        alpha_overlap = _alpha_sphere_overlap(copy_metrics, pooled_metrics)
        contact = _pocket_contact(copy_metrics, pooled_metrics)
        pairings = _pairings(
            resolved,
            selected["selected_result"]["chains_represented"],
            copy_metrics,
        )
        corresponding_validation = _corresponding_copy_validation(pairings, copy_metrics)
        metrics = _metrics(
            ranking=ranking,
            selected=selected,
            grid_audit=grid_audit,
            grid_points=grid_points,
            resolved=resolved,
            box_overlap=box_overlap,
            grid_overlap=grid_overlap,
            alpha_overlap=alpha_overlap,
            contact=contact,
            pairings=pairings,
            copy_metrics=copy_metrics,
            pooled_metrics=pooled_metrics,
            corresponding_validation=corresponding_validation,
        )
        outputs = _write_outputs(
            report_directory=report_directory,
            frozen_manifest=frozen_manifest,
            inventory=inventory,
            resolved=resolved,
            atom_metrics=atom_metrics,
            box_overlap=box_overlap,
            grid_overlap=grid_overlap,
            alpha_overlap=alpha_overlap,
            contact=contact,
            copy_metrics=copy_metrics,
            pairings=pairings,
            corresponding_validation=corresponding_validation,
            pooled_metrics=pooled_metrics,
            metrics=metrics,
        )
        return Stage7ValidationResult(
            stage_passed=metrics.stage_passed,
            report_directory=report_directory,
            outputs=outputs,
            metrics=metrics,
        )
    except Stage7ValidationError:
        raise
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as error:
        raise Stage7ValidationError("unexpected_error", str(error)) from error
    except ArtifactWriteError as error:
        raise Stage7ValidationError("export_failure", str(error)) from error


def _parse_hetero_ligands(structure_path: Path) -> dict[str, LigandCopy]:
    if not structure_path.exists():
        raise Stage7ValidationError("structure_missing", "structure file is missing")
    groups: dict[str, LigandCopy] = {}
    for line in structure_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("HETATM"):
            continue
        atom_name = line[12:16].strip()
        if _element(line, atom_name).upper() == "H":
            continue
        residue_name = line[17:20].strip().upper()
        chain_id = line[21:22].strip() or None
        residue_number = int(line[22:26])
        insertion_code = line[26:27].strip() or None
        ligand_id = f"{chain_id or ''}:{residue_name}:{residue_number}{insertion_code or ''}"
        atom = LigandAtom(
            atom_name=atom_name,
            element=_element(line, atom_name),
            coordinate=AtomCoordinate(
                x=float(line[30:38]),
                y=float(line[38:46]),
                z=float(line[46:54]),
                element=_element(line, atom_name),
                atom_name=atom_name,
            ),
            occupancy=_optional_float(line[54:60]),
            alternate_location=line[16:17].strip() or None,
        )
        groups.setdefault(
            ligand_id,
            LigandCopy(
                ligand_id=ligand_id,
                residue_name=residue_name,
                residue_number=residue_number,
                chain_id=chain_id,
                insertion_code=insertion_code,
            ),
        ).atoms.append(atom)
    if not groups:
        raise Stage7ValidationError("no_hetero_compounds", "structure has no hetero atoms")
    return groups


def _inventory(groups: dict[str, LigandCopy]) -> list[LigandInventoryRecord]:
    records: list[LigandInventoryRecord] = []
    for ligand in sorted(groups.values(), key=lambda item: item.ligand_id):
        retained, reason = _classify_ligand(ligand)
        atoms = [atom.coordinate for atom in ligand.atoms]
        records.append(
            LigandInventoryRecord(
                ligand_id=ligand.ligand_id,
                residue_name=ligand.residue_name,
                residue_number=ligand.residue_number,
                chain_id=ligand.chain_id,
                heavy_atom_count=len(ligand.atoms),
                atom_names=sorted(atom.atom_name for atom in ligand.atoms),
                centroid=centroid(atoms),
                bounding_box=_bounding_box(atoms),
                classification_reason=reason,
                retained=retained,
            )
        )
    return records


def _classify_ligand(ligand: LigandCopy) -> tuple[bool, str]:
    name = ligand.residue_name.upper()
    if name in WATER_NAMES:
        return False, "water_excluded"
    if name in ION_NAMES and len(ligand.atoms) == 1:
        return False, "common_ion_excluded"
    if name in MODIFIED_AMINO_ACID_CODES:
        return False, "protein_modification_excluded"
    if name in BUFFER_OR_ADDITIVE_NAMES:
        return False, "buffer_or_crystallization_additive_excluded"
    return True, "retained_candidate_ligand"


def _resolve_ligands(
    inventory: list[LigandInventoryRecord],
    groups: dict[str, LigandCopy],
    expected_name: str,
) -> list[LigandCopy]:
    retained = [
        item for item in inventory if item.retained and item.residue_name == expected_name.upper()
    ]
    if not retained:
        raise Stage7ValidationError("ligand_not_found", f"ligand {expected_name} not found")
    return [groups[item.ligand_id] for item in retained]


def _load_grid_points(path: Path) -> list[AtomCoordinate]:
    if not path.exists():
        raise Stage7ValidationError("grid_missing", "Stage 6 grid CSV is missing")
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    try:
        points = [
            AtomCoordinate(
                x=float(row["x"]),
                y=float(row["y"]),
                z=float(row["z"]),
                atom_name="GP",
            )
            for row in rows
        ]
    except (KeyError, ValueError) as error:
        raise Stage7ValidationError("grid_invalid", str(error)) from error
    if not points:
        raise Stage7ValidationError("grid_invalid", "grid contains no points")
    return points


def _resolve_pocket_atoms(
    structure_path: Path,
    candidates: list[FpocketCandidate],
) -> list[AtomCoordinate]:
    residue_keys = {
        _identity_key(residue)
        for candidate in candidates
        for residue in candidate.residues
    }
    atoms: list[AtomCoordinate] = []
    for line in structure_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("ATOM"):
            continue
        residue = ResidueIdentity(
            chain_id=line[21:22].strip() or None,
            residue_name=line[17:20].strip().upper(),
            residue_number=int(line[22:26]),
            insertion_code=line[26:27].strip() or None,
        )
        if _identity_key(residue) not in residue_keys:
            continue
        atom_name = line[12:16].strip()
        element = _element(line, atom_name)
        if element.upper() == "H":
            continue
        atoms.append(
            AtomCoordinate(
                x=float(line[30:38]),
                y=float(line[38:46]),
                z=float(line[46:54]),
                element=element,
                atom_name=atom_name,
            )
        )
    if not atoms:
        raise Stage7ValidationError(
            "selected_pocket_geometry_missing",
            "selected pocket atoms could not be resolved",
        )
    return atoms


def _ligand_atom_metrics(ligands: list[LigandCopy]) -> dict[str, Any]:
    return {
        ligand.ligand_id: {
            "heavy_atom_count": len(ligand.atoms),
            "atoms": [atom.model_dump(mode="json") for atom in ligand.atoms],
            "centroid": centroid(
                [atom.coordinate for atom in ligand.atoms]
            ).model_dump(mode="json"),
        }
        for ligand in ligands
    }


def _ligand_copy_metrics(
    *,
    ligands: list[LigandCopy],
    docking_box: DockingBox,
    grid_points: list[AtomCoordinate],
    alpha_spheres: list[AlphaSphere],
    pocket_atoms: list[AtomCoordinate],
) -> dict[str, Any]:
    return {
        ligand.ligand_id: _single_ligand_copy_metrics(
            ligand=ligand,
            docking_box=docking_box,
            grid_points=grid_points,
            alpha_spheres=alpha_spheres,
            pocket_atoms=pocket_atoms,
        )
        for ligand in sorted(ligands, key=lambda item: item.ligand_id)
    }


def _single_ligand_copy_metrics(
    *,
    ligand: LigandCopy,
    docking_box: DockingBox,
    grid_points: list[AtomCoordinate],
    alpha_spheres: list[AlphaSphere],
    pocket_atoms: list[AtomCoordinate],
) -> dict[str, Any]:
    ligand_atoms = [atom.coordinate for atom in ligand.atoms]
    atom_states = [_atom_box_state(atom, docking_box) for atom in ligand_atoms]
    inside_count = sum(1 for state in atom_states if state["state"] in {"inside", "boundary"})
    nearest_grid_distances = [
        min(_distance(atom, point) for point in grid_points) for atom in ligand_atoms
    ]
    grid_center = centroid(grid_points)
    ligand_center = centroid(ligand_atoms)
    alpha_surface_distances = [
        min(_sphere_surface_distance(atom, sphere) for sphere in alpha_spheres)
        for atom in ligand_atoms
    ]
    nearest_pocket_distances = [
        min(_distance(atom, pocket_atom) for pocket_atom in pocket_atoms)
        for atom in ligand_atoms
    ]
    contact_count = sum(
        distance <= LIGAND_CONTACT_DISTANCE_ANGSTROM for distance in nearest_pocket_distances
    )
    copy_pass_failures = _copy_failed_checks(
        centroid_inside=bool(ligand_center and _inside_box(ligand_center, docking_box)),
        box_coverage=inside_count / len(ligand_atoms),
        grid_coverage_3=(
            sum(distance <= 3.0 for distance in nearest_grid_distances)
            / len(nearest_grid_distances)
        ),
        alpha_coverage=(
            sum(distance <= 1e-9 for distance in alpha_surface_distances)
            / len(alpha_surface_distances)
        ),
    )
    return {
        "ligand_id": ligand.ligand_id,
        "ligand_chain_id": ligand.chain_id,
        "ligand_residue_name": ligand.residue_name,
        "ligand_residue_number": ligand.residue_number,
        "ligand_insertion_code": ligand.insertion_code,
        "heavy_atom_count": len(ligand_atoms),
        "centroid": ligand_center.model_dump(mode="json") if ligand_center else None,
        "centroid_inside_box": bool(ligand_center and _inside_box(ligand_center, docking_box)),
        "heavy_atom_box_coverage": inside_count / len(ligand_atoms),
        "atom_box_states": atom_states,
        "nearest_grid_distances": nearest_grid_distances,
        "grid_coverage_by_threshold": {
            str(threshold): (
                sum(distance <= threshold for distance in nearest_grid_distances)
                / len(nearest_grid_distances)
            )
            for threshold in GRID_COVERAGE_THRESHOLDS
        },
        "mean_nearest_grid_distance": statistics.fmean(nearest_grid_distances),
        "median_nearest_grid_distance": statistics.median(nearest_grid_distances),
        "maximum_nearest_grid_distance": max(nearest_grid_distances),
        "centroid_to_grid_centroid_distance": (
            _distance(ligand_center, grid_center)
            if ligand_center is not None and grid_center is not None
            else None
        ),
        "alpha_sphere_coverage": (
            sum(distance <= 1e-9 for distance in alpha_surface_distances)
            / len(alpha_surface_distances)
        ),
        "mean_alpha_sphere_surface_distance": statistics.fmean(alpha_surface_distances),
        "maximum_alpha_sphere_surface_distance": max(alpha_surface_distances),
        "alpha_sphere_surface_distances": alpha_surface_distances,
        "minimum_ligand_to_pocket_atom_distance": min(nearest_pocket_distances),
        "mean_nearest_pocket_atom_distance": statistics.fmean(nearest_pocket_distances),
        "median_nearest_pocket_atom_distance": statistics.median(nearest_pocket_distances),
        "maximum_nearest_pocket_atom_distance": max(nearest_pocket_distances),
        "atoms_within_contact_distance": contact_count,
        "fraction_within_contact_distance": contact_count / len(nearest_pocket_distances),
        "nearest_pocket_atom_distances": nearest_pocket_distances,
        "contact_distance_angstrom": LIGAND_CONTACT_DISTANCE_ANGSTROM,
        "scientific_passed": not copy_pass_failures,
        "failed_checks": copy_pass_failures,
    }


def _pooled_metrics(copy_metrics: dict[str, Any]) -> dict[str, Any]:
    grid_distances = [
        distance
        for metrics in copy_metrics.values()
        for distance in metrics["nearest_grid_distances"]
    ]
    alpha_distances = [
        distance
        for metrics in copy_metrics.values()
        for distance in metrics["alpha_sphere_surface_distances"]
    ]
    pocket_distances = [
        distance
        for metrics in copy_metrics.values()
        for distance in metrics["nearest_pocket_atom_distances"]
    ]
    total_atoms = sum(metrics["heavy_atom_count"] for metrics in copy_metrics.values())
    box_inside = sum(
        metrics["heavy_atom_box_coverage"] * metrics["heavy_atom_count"]
        for metrics in copy_metrics.values()
    )
    alpha_inside = sum(
        metrics["alpha_sphere_coverage"] * metrics["heavy_atom_count"]
        for metrics in copy_metrics.values()
    )
    contacts = sum(metrics["atoms_within_contact_distance"] for metrics in copy_metrics.values())
    grid_center_distances = [
        metrics["centroid_to_grid_centroid_distance"]
        for metrics in copy_metrics.values()
        if metrics["centroid_to_grid_centroid_distance"] is not None
    ]
    return {
        "label": "pooled_across_equivalent_copies_not_used_for_pass",
        "copy_count": len(copy_metrics),
        "heavy_atom_count": total_atoms,
        "centroid_inside_box_any_copy": any(
            metrics["centroid_inside_box"] for metrics in copy_metrics.values()
        ),
        "heavy_atom_box_coverage": box_inside / total_atoms if total_atoms else 0.0,
        "grid_coverage_by_threshold": {
            str(threshold): (
                sum(distance <= threshold for distance in grid_distances) / len(grid_distances)
                if grid_distances
                else 0.0
            )
            for threshold in GRID_COVERAGE_THRESHOLDS
        },
        "mean_nearest_grid_distance": (
            statistics.fmean(grid_distances) if grid_distances else None
        ),
        "median_nearest_grid_distance": (
            statistics.median(grid_distances) if grid_distances else None
        ),
        "maximum_nearest_grid_distance": max(grid_distances) if grid_distances else None,
        "alpha_sphere_coverage": alpha_inside / total_atoms if total_atoms else 0.0,
        "mean_alpha_sphere_surface_distance": (
            statistics.fmean(alpha_distances) if alpha_distances else None
        ),
        "maximum_alpha_sphere_surface_distance": max(alpha_distances) if alpha_distances else None,
        "minimum_ligand_to_pocket_atom_distance": (
            min(pocket_distances) if pocket_distances else None
        ),
        "mean_nearest_pocket_atom_distance": (
            statistics.fmean(pocket_distances) if pocket_distances else None
        ),
        "median_nearest_pocket_atom_distance": (
            statistics.median(pocket_distances) if pocket_distances else None
        ),
        "fraction_within_contact_distance": contacts / total_atoms if total_atoms else 0.0,
        "centroid_to_grid_centroid_distance": (
            statistics.fmean(grid_center_distances) if grid_center_distances else None
        ),
    }


def _box_overlap(copy_metrics: dict[str, Any], pooled_metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "pooled_label": pooled_metrics["label"],
        "pooled_descriptive_only": True,
        "per_ligand": {
            ligand_id: {
                "heavy_atoms_inside_box": round(
                    metrics["heavy_atom_box_coverage"] * metrics["heavy_atom_count"]
                ),
                "heavy_atoms_outside_box": round(
                    metrics["heavy_atom_count"]
                    - (metrics["heavy_atom_box_coverage"] * metrics["heavy_atom_count"])
                ),
                "fraction_inside_box": metrics["heavy_atom_box_coverage"],
                "centroid_inside_box": metrics["centroid_inside_box"],
                "atom_states": metrics["atom_box_states"],
            }
            for ligand_id, metrics in copy_metrics.items()
        },
        "overall_fraction_inside_box": pooled_metrics["heavy_atom_box_coverage"],
        "any_centroid_inside_box": pooled_metrics["centroid_inside_box_any_copy"],
    }


def _grid_overlap(copy_metrics: dict[str, Any], pooled_metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "pooled_label": pooled_metrics["label"],
        "pooled_descriptive_only": True,
        "per_ligand": {
            ligand_id: {
                "nearest_grid_distances": metrics["nearest_grid_distances"],
                "coverage_by_threshold": metrics["grid_coverage_by_threshold"],
                "mean_nearest_grid_distance": metrics["mean_nearest_grid_distance"],
                "median_nearest_grid_distance": metrics["median_nearest_grid_distance"],
                "maximum_nearest_grid_distance": metrics["maximum_nearest_grid_distance"],
                "ligand_centroid_to_grid_centroid_distance": (
                    metrics["centroid_to_grid_centroid_distance"]
                ),
            }
            for ligand_id, metrics in copy_metrics.items()
        },
        "nearest_grid_distances": [
            distance
            for metrics in copy_metrics.values()
            for distance in metrics["nearest_grid_distances"]
        ],
        "mean_nearest_grid_distance": pooled_metrics["mean_nearest_grid_distance"],
        "median_nearest_grid_distance": pooled_metrics["median_nearest_grid_distance"],
        "maximum_nearest_grid_distance": pooled_metrics["maximum_nearest_grid_distance"],
        "coverage_by_threshold": pooled_metrics["grid_coverage_by_threshold"],
        "ligand_centroid_to_grid_centroid_distance": (
            pooled_metrics["centroid_to_grid_centroid_distance"]
        ),
    }


def _alpha_sphere_overlap(
    copy_metrics: dict[str, Any],
    pooled_metrics: dict[str, Any],
) -> dict[str, Any]:
    return {
        "pooled_label": pooled_metrics["label"],
        "pooled_descriptive_only": True,
        "per_ligand": {
            ligand_id: {
                "ligand_heavy_atom_alpha_sphere_coverage": metrics["alpha_sphere_coverage"],
                "mean_surface_distance": metrics["mean_alpha_sphere_surface_distance"],
                "maximum_surface_distance": metrics["maximum_alpha_sphere_surface_distance"],
                "surface_distances": metrics["alpha_sphere_surface_distances"],
            }
            for ligand_id, metrics in copy_metrics.items()
        },
        "ligand_heavy_atom_alpha_sphere_coverage": pooled_metrics["alpha_sphere_coverage"],
        "mean_surface_distance": pooled_metrics["mean_alpha_sphere_surface_distance"],
        "maximum_surface_distance": pooled_metrics["maximum_alpha_sphere_surface_distance"],
        "surface_distances": [
            distance
            for metrics in copy_metrics.values()
            for distance in metrics["alpha_sphere_surface_distances"]
        ],
    }


def _pocket_contact(
    copy_metrics: dict[str, Any],
    pooled_metrics: dict[str, Any],
) -> dict[str, Any]:
    return {
        "pooled_label": pooled_metrics["label"],
        "pooled_descriptive_only": True,
        "per_ligand": {
            ligand_id: {
                "minimum_ligand_to_pocket_atom_distance": (
                    metrics["minimum_ligand_to_pocket_atom_distance"]
                ),
                "mean_nearest_pocket_atom_distance": metrics["mean_nearest_pocket_atom_distance"],
                "median_nearest_pocket_atom_distance": (
                    metrics["median_nearest_pocket_atom_distance"]
                ),
                "maximum_nearest_pocket_atom_distance": (
                    metrics["maximum_nearest_pocket_atom_distance"]
                ),
                "atoms_within_contact_distance": metrics["atoms_within_contact_distance"],
                "fraction_within_contact_distance": metrics["fraction_within_contact_distance"],
                "nearest_pocket_atom_distances": metrics["nearest_pocket_atom_distances"],
            }
            for ligand_id, metrics in copy_metrics.items()
        },
        "minimum_ligand_to_pocket_atom_distance": (
            pooled_metrics["minimum_ligand_to_pocket_atom_distance"]
        ),
        "mean_nearest_pocket_atom_distance": pooled_metrics["mean_nearest_pocket_atom_distance"],
        "median_nearest_pocket_atom_distance": (
            pooled_metrics["median_nearest_pocket_atom_distance"]
        ),
        "fraction_within_contact_distance": pooled_metrics["fraction_within_contact_distance"],
        "nearest_pocket_atom_distances": [
            distance
            for metrics in copy_metrics.values()
            for distance in metrics["nearest_pocket_atom_distances"]
        ],
        "contact_distance_angstrom": LIGAND_CONTACT_DISTANCE_ANGSTROM,
    }


def _pairings(
    ligands: list[LigandCopy],
    selected_chains: list[str],
    copy_metrics: dict[str, Any],
) -> list[dict[str, Any]]:
    selected_chain_set = {_normalize_chain_id(chain_id) for chain_id in selected_chains}
    return [
        {
            "ligand_id": ligand.ligand_id,
            "ligand_chain_id": ligand.chain_id,
            "selected_pocket_chain_id": chain_id,
            "chain_overlap": ligand.chain_id == chain_id,
            "classification": _pairing_classification(
                _normalize_chain_id(ligand.chain_id),
                _normalize_chain_id(chain_id),
                selected_chain_set,
            ),
            "ligand_copy_scientific_passed": copy_metrics[ligand.ligand_id][
                "scientific_passed"
            ],
        }
        for ligand in ligands
        for chain_id in selected_chains
    ]


def _normalize_chain_id(chain_id: str | None) -> str | None:
    return chain_id if chain_id not in {"", None} else None


def _pairing_classification(
    ligand_chain_id: str | None,
    selected_chain_id: str | None,
    selected_chain_set: set[str | None],
) -> str:
    if ligand_chain_id is None or selected_chain_id is None:
        return "ambiguous"
    if ligand_chain_id == selected_chain_id:
        return "corresponding"
    if ligand_chain_id in selected_chain_set:
        return "non_corresponding_equivalent_copy"
    return "chain_compatible"


def _corresponding_copy_validation(
    pairings: list[dict[str, Any]],
    copy_metrics: dict[str, Any],
) -> dict[str, Any]:
    corresponding = [
        pairing for pairing in pairings if pairing["classification"] == "corresponding"
    ]
    validated = [
        pairing
        for pairing in corresponding
        if copy_metrics[pairing["ligand_id"]]["scientific_passed"]
    ]
    return {
        "pass_policy": "at_least_one_corresponding_copy_meets_fixed_thresholds",
        "pooled_metrics_used_for_pass": False,
        "pooled_metrics_label": "pooled_across_equivalent_copies_not_used_for_pass",
        "corresponding_copy_count": len(corresponding),
        "validated_corresponding_copy_count": len(validated),
        "stage7_scientific_validation_passed": bool(validated),
        "all_pairings": pairings,
        "corresponding_pairings": corresponding,
        "validated_corresponding_pairings": validated,
        "failed_corresponding_pairings": [
            {
                **pairing,
                "failed_checks": copy_metrics[pairing["ligand_id"]]["failed_checks"],
            }
            for pairing in corresponding
            if not copy_metrics[pairing["ligand_id"]]["scientific_passed"]
        ],
        "failure_reason": (
            None
            if validated
            else "no_corresponding_ligand_copy_meets_thresholds"
            if corresponding
            else "no_corresponding_ligand_copy"
        ),
    }


def _copy_failed_checks(
    *,
    centroid_inside: bool,
    box_coverage: float,
    grid_coverage_3: float,
    alpha_coverage: float,
) -> list[str]:
    failures: list[str] = []
    if not centroid_inside:
        failures.append("ligand_centroid_outside_box")
    if box_coverage < 0.90:
        failures.append("ligand_box_coverage_below_0.90")
    if grid_coverage_3 < 0.80:
        failures.append("ligand_grid_coverage_3.0_below_0.80")
    if alpha_coverage < 0.75:
        failures.append("ligand_alpha_sphere_coverage_below_0.75")
    return failures


def _metrics(
    *,
    ranking: Any,
    selected: dict[str, Any],
    grid_audit: dict[str, Any],
    grid_points: list[AtomCoordinate],
    resolved: list[LigandCopy],
    box_overlap: dict[str, Any],
    grid_overlap: dict[str, Any],
    alpha_overlap: dict[str, Any],
    contact: dict[str, Any],
    pairings: list[dict[str, Any]],
    copy_metrics: dict[str, Any],
    pooled_metrics: dict[str, Any],
    corresponding_validation: dict[str, Any],
) -> Stage7Metrics:
    selected_result = selected["selected_result"]
    all_atoms = [atom for ligand in resolved for atom in ligand.atoms]
    failed = _failed_checks(corresponding_validation, resolved)
    return Stage7Metrics(
        technical_execution_passed=True,
        scientific_validation_passed=not failed,
        stage_passed=not failed,
        selected_frozen_pocket_id=selected_result["result_id"],
        ranking_score=selected_result["ranking_score"],
        score_label=selected_result["score_label"],
        frozen_grid_checksum=grid_audit.get("checksum") or _grid_checksum(grid_points),
        ligand_residue_name=resolved[0].residue_name if resolved else None,
        ligand_residue_number=resolved[0].residue_number if resolved else None,
        ligand_chain_ids=sorted({ligand.chain_id or "" for ligand in resolved}),
        ligand_heavy_atom_count=len(all_atoms),
        ligand_copy_count=len(resolved),
        centroid_inside_box=pooled_metrics["centroid_inside_box_any_copy"],
        heavy_atom_box_coverage=pooled_metrics["heavy_atom_box_coverage"],
        grid_coverage_by_threshold=pooled_metrics["grid_coverage_by_threshold"],
        mean_nearest_grid_distance=pooled_metrics["mean_nearest_grid_distance"],
        median_nearest_grid_distance=pooled_metrics["median_nearest_grid_distance"],
        maximum_nearest_grid_distance=pooled_metrics["maximum_nearest_grid_distance"],
        alpha_sphere_coverage=pooled_metrics["alpha_sphere_coverage"],
        centroid_to_grid_centroid_distance=pooled_metrics["centroid_to_grid_centroid_distance"],
        minimum_ligand_to_pocket_atom_distance=(
            pooled_metrics["minimum_ligand_to_pocket_atom_distance"]
        ),
        selected_pocket_chains=selected_result["chains_represented"],
        equivalent_copy_ambiguity=len(resolved) > 1 or len(pairings) > len(resolved),
        corresponding_copy_count=corresponding_validation["corresponding_copy_count"],
        validated_corresponding_copy_count=corresponding_validation[
            "validated_corresponding_copy_count"
        ],
        ligand_copy_metrics=copy_metrics,
        corresponding_copy_validation=corresponding_validation,
        failed_checks=failed,
        warnings=[],
    )


def _failed_checks(
    corresponding_validation: dict[str, Any],
    resolved: list[LigandCopy],
) -> list[str]:
    failures: list[str] = []
    if not resolved:
        failures.append("ligand_not_found")
    if not corresponding_validation["stage7_scientific_validation_passed"]:
        reason = corresponding_validation["failure_reason"]
        if reason:
            failures.append(reason)
        for pairing in corresponding_validation["failed_corresponding_pairings"]:
            failures.extend(
                failure
                for failure in pairing["failed_checks"]
                if failure not in failures
            )
    return failures


def _write_outputs(
    *,
    report_directory: Path,
    frozen_manifest: list[dict[str, Any]],
    inventory: list[LigandInventoryRecord],
    resolved: list[LigandCopy],
    atom_metrics: dict[str, Any],
    box_overlap: dict[str, Any],
    grid_overlap: dict[str, Any],
    alpha_overlap: dict[str, Any],
    contact: dict[str, Any],
    copy_metrics: dict[str, Any],
    pairings: list[dict[str, Any]],
    corresponding_validation: dict[str, Any],
    pooled_metrics: dict[str, Any],
    metrics: Stage7Metrics,
) -> dict[str, Path]:
    outputs = _expected_outputs(report_directory)
    _write_json(outputs["frozen_input_manifest"], frozen_manifest)
    _write_json(
        outputs["ligand_candidate_inventory"],
        [item.model_dump(mode="json") for item in inventory],
    )
    _write_json(outputs["resolved_ligands"], [item.model_dump(mode="json") for item in resolved])
    _write_json(outputs["ligand_atom_metrics"], atom_metrics)
    _write_json(outputs["ligand_box_overlap"], box_overlap)
    _write_json(outputs["ligand_grid_overlap"], grid_overlap)
    _write_json(outputs["ligand_alpha_sphere_overlap"], alpha_overlap)
    _write_json(outputs["ligand_pocket_contact"], contact)
    _write_json(outputs["ligand_copy_metrics"], copy_metrics)
    _write_json(outputs["ligand_copy_pairings"], pairings)
    _write_json(outputs["corresponding_copy_validation"], corresponding_validation)
    _write_json(outputs["pooled_metrics"], pooled_metrics)
    _write_json(outputs["stage7_metrics"], metrics.model_dump(mode="json"))
    _write_text(outputs["summary"], _summary(metrics))
    return outputs


def _summary(metrics: Stage7Metrics) -> str:
    lines = [
        "# GSK3B Stage 7 Retrospective Ligand Validation",
        "",
        RETROSPECTIVE_STATEMENT,
        "",
        f"- Technical execution passed: {'yes' if metrics.technical_execution_passed else 'no'}",
        (
            "- Scientific validation passed: "
            f"{'yes' if metrics.scientific_validation_passed else 'no'}"
        ),
        f"- Stage 7 passed: {'yes' if metrics.stage_passed else 'no'}",
        f"- Selected frozen pocket ID: {metrics.selected_frozen_pocket_id or 'none'}",
        f"- Ranking score: {_fmt(metrics.ranking_score)}",
        f"- Score label: {metrics.score_label}",
        f"- Frozen grid checksum: {metrics.frozen_grid_checksum or 'missing'}",
        f"- Ligand residue name: {metrics.ligand_residue_name or 'none'}",
        f"- Ligand residue number: {metrics.ligand_residue_number or 'none'}",
        f"- Ligand chain IDs: {', '.join(metrics.ligand_chain_ids) or 'none'}",
        f"- Ligand heavy-atom count: {metrics.ligand_heavy_atom_count}",
        f"- Ligand copy count: {metrics.ligand_copy_count}",
        f"- Pooled metrics label: {metrics.pooled_metrics_label}",
        "- Pooled metrics used for scientific pass/fail: no",
        f"- Pooled centroid inside box: {'yes' if metrics.centroid_inside_box else 'no'}",
        f"- Pooled heavy-atom box coverage: {metrics.heavy_atom_box_coverage:.3f}",
        f"- Pooled grid coverage by threshold: {metrics.grid_coverage_by_threshold}",
        f"- Pooled mean nearest-grid distance: {_fmt(metrics.mean_nearest_grid_distance)}",
        f"- Pooled median nearest-grid distance: {_fmt(metrics.median_nearest_grid_distance)}",
        f"- Pooled maximum nearest-grid distance: {_fmt(metrics.maximum_nearest_grid_distance)}",
        f"- Pooled alpha-sphere coverage: {metrics.alpha_sphere_coverage:.3f}",
        (
            "- Pooled centroid-to-grid-centroid distance: "
            f"{_fmt(metrics.centroid_to_grid_centroid_distance)}"
        ),
        (
            "- Minimum ligand-to-pocket-atom distance: "
            f"{_fmt(metrics.minimum_ligand_to_pocket_atom_distance)}"
        ),
        f"- Selected pocket chains: {', '.join(metrics.selected_pocket_chains) or 'none'}",
        f"- Equivalent-copy ambiguity: {'yes' if metrics.equivalent_copy_ambiguity else 'no'}",
        f"- Corresponding copies: {metrics.corresponding_copy_count}",
        f"- Validated corresponding copies: {metrics.validated_corresponding_copy_count}",
        (
            "- Final Stage 7 reason: "
            f"{metrics.corresponding_copy_validation.get('failure_reason') or 'validated'}"
        ),
        "",
        (
            "Equivalent crystallographic ligand copies were evaluated independently. "
            "Pooled metrics were not used for scientific pass/fail."
        ),
        "",
        "## Ligand Copies",
        *_copy_summary_lines(metrics),
        "",
        "## Pairings",
        *_pairing_summary_lines(metrics),
        "",
        "## Failed Checks",
        *([f"- {failure}" for failure in metrics.failed_checks] or ["- None"]),
        "",
        "No Stage 1-6 output was altered or recalculated. No docking or visualization occurred.",
    ]
    return "\n".join(lines) + "\n"


def _copy_summary_lines(metrics: Stage7Metrics) -> list[str]:
    lines: list[str] = []
    for ligand_id, copy_metrics in metrics.ligand_copy_metrics.items():
        lines.extend(
            [
                f"- Ligand copy: {ligand_id}",
                f"  - Chain: {copy_metrics['ligand_chain_id'] or 'blank'}",
                f"  - Heavy atoms: {copy_metrics['heavy_atom_count']}",
                (
                    "  - Centroid inside box: "
                    f"{'yes' if copy_metrics['centroid_inside_box'] else 'no'}"
                ),
                f"  - Box coverage: {copy_metrics['heavy_atom_box_coverage']:.3f}",
                f"  - Grid coverage: {copy_metrics['grid_coverage_by_threshold']}",
                f"  - Alpha-sphere coverage: {copy_metrics['alpha_sphere_coverage']:.3f}",
                (
                    "  - Minimum ligand-to-pocket-atom distance: "
                    f"{_fmt(copy_metrics['minimum_ligand_to_pocket_atom_distance'])}"
                ),
                (
                    "  - Scientific pass: "
                    f"{'yes' if copy_metrics['scientific_passed'] else 'no'}"
                ),
            ]
        )
    return lines or ["- None"]


def _pairing_summary_lines(metrics: Stage7Metrics) -> list[str]:
    pairings = metrics.corresponding_copy_validation.get("corresponding_pairings", [])
    all_pairings = metrics.corresponding_copy_validation.get("all_pairings", [])
    source = all_pairings or pairings
    return [
        (
            f"- {pairing['ligand_id']} -> pocket chain "
            f"{pairing['selected_pocket_chain_id'] or 'blank'}: {pairing['classification']}"
        )
        for pairing in source
    ] or ["- None"]


def _atom_box_state(atom: AtomCoordinate, box: DockingBox) -> dict[str, Any]:
    inside = _inside_box(atom, box)
    on_boundary = any(
        abs(value) <= 1e-9
        for value in [
            atom.x - box.min_x,
            atom.x - box.max_x,
            atom.y - box.min_y,
            atom.y - box.max_y,
            atom.z - box.min_z,
            atom.z - box.max_z,
        ]
    )
    return {
        "atom": atom.model_dump(mode="json"),
        "state": "boundary" if inside and on_boundary else "inside" if inside else "outside",
        "maximum_outside_distance_by_axis": max(
            max(box.min_x - atom.x, 0.0, atom.x - box.max_x),
            max(box.min_y - atom.y, 0.0, atom.y - box.max_y),
            max(box.min_z - atom.z, 0.0, atom.z - box.max_z),
        ),
        "minimum_margin_to_box_face": min(
            atom.x - box.min_x,
            box.max_x - atom.x,
            atom.y - box.min_y,
            box.max_y - atom.y,
            atom.z - box.min_z,
            box.max_z - atom.z,
        ),
    }


def _inside_box(atom: AtomCoordinate, box: DockingBox) -> bool:
    return (
        box.min_x - 1e-9 <= atom.x <= box.max_x + 1e-9
        and box.min_y - 1e-9 <= atom.y <= box.max_y + 1e-9
        and box.min_z - 1e-9 <= atom.z <= box.max_z + 1e-9
    )


def _sphere_surface_distance(atom: AtomCoordinate, sphere: AlphaSphere) -> float:
    return max(0.0, _distance(atom, sphere.center) - sphere.radius_angstrom)


def _distance(first: AtomCoordinate, second: AtomCoordinate) -> float:
    return math.sqrt(
        ((first.x - second.x) ** 2)
        + ((first.y - second.y) ** 2)
        + ((first.z - second.z) ** 2)
    )


def _bounding_box(atoms: list[AtomCoordinate]) -> dict[str, float]:
    if not atoms:
        return {}
    return {
        "min_x": min(atom.x for atom in atoms),
        "max_x": max(atom.x for atom in atoms),
        "min_y": min(atom.y for atom in atoms),
        "max_y": max(atom.y for atom in atoms),
        "min_z": min(atom.z for atom in atoms),
        "max_z": max(atom.z for atom in atoms),
    }


def _identity_key(identity: ResidueIdentity) -> tuple[str | None, str, int, str | None]:
    return (
        identity.chain_id,
        identity.residue_name,
        identity.residue_number,
        identity.insertion_code,
    )


def _element(line: str, atom_name: str) -> str:
    element = line[76:78].strip() if len(line) >= 78 else ""
    return element or atom_name[:1]


def _optional_float(value: str) -> float | None:
    stripped = value.strip()
    return float(stripped) if stripped else None


def _frozen_manifest(paths: list[Path]) -> list[dict[str, Any]]:
    manifest = []
    for path in paths:
        if not path.exists():
            raise Stage7ValidationError(
                "missing_stage6_output",
                f"missing frozen input: {path.name}",
            )
        content = path.read_bytes()
        manifest.append(
            {
                "path": _user_facing_path(path),
                "sha256": sha256_bytes(content),
                "size_bytes": len(content),
            }
        )
    return manifest


def _user_facing_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPOSITORY_ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


def _grid_checksum(points: list[AtomCoordinate]) -> str:
    digest = hashlib.sha256()
    for point in points:
        digest.update(f"{point.x:.6f},{point.y:.6f},{point.z:.6f}\n".encode())
    return digest.hexdigest()


def _load_json(path: Path, missing_kind: str) -> Any:
    if not path.exists():
        raise Stage7ValidationError(missing_kind, f"missing input: {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: object) -> None:
    atomic_write_bytes(path, json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"))


def _write_text(path: Path, content: str) -> None:
    atomic_write_bytes(path, content.encode("utf-8"))


def _prepare_report_directory(report_directory: Path) -> None:
    report_directory.mkdir(parents=True, exist_ok=True)
    for name in REQUIRED_OUTPUT_NAMES:
        (report_directory / name).unlink(missing_ok=True)


def _expected_outputs(report_directory: Path) -> dict[str, Path]:
    return {
        "frozen_input_manifest": report_directory / "frozen_input_manifest.json",
        "ligand_candidate_inventory": report_directory / "ligand_candidate_inventory.json",
        "resolved_ligands": report_directory / "resolved_ligands.json",
        "ligand_atom_metrics": report_directory / "ligand_atom_metrics.json",
        "ligand_box_overlap": report_directory / "ligand_box_overlap.json",
        "ligand_grid_overlap": report_directory / "ligand_grid_overlap.json",
        "ligand_alpha_sphere_overlap": report_directory / "ligand_alpha_sphere_overlap.json",
        "ligand_pocket_contact": report_directory / "ligand_pocket_contact.json",
        "ligand_copy_metrics": report_directory / "ligand_copy_metrics.json",
        "ligand_copy_pairings": report_directory / "ligand_copy_pairings.json",
        "corresponding_copy_validation": report_directory / "corresponding_copy_validation.json",
        "pooled_metrics": report_directory / "pooled_metrics.json",
        "stage7_metrics": report_directory / "stage7_metrics.json",
        "summary": report_directory / "stage7_summary.md",
    }


def _fmt(value: float | None) -> str:
    return "missing" if value is None else f"{value:.6f}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structure", type=Path, default=DEFAULT_STRUCTURE_PATH)
    parser.add_argument("--ranking", type=Path, default=DEFAULT_STAGE5_RANKING)
    parser.add_argument("--selected-pocket", type=Path, default=DEFAULT_STAGE6_SELECTED)
    parser.add_argument("--grid-audit", type=Path, default=DEFAULT_STAGE6_GRID_AUDIT)
    parser.add_argument("--docking-box", type=Path, default=DEFAULT_STAGE6_DOCKING_BOX)
    parser.add_argument("--grid-csv", type=Path, default=DEFAULT_STAGE6_GRID_CSV)
    parser.add_argument("--report-directory", type=Path, default=DEFAULT_REPORT_DIR)
    parser.add_argument("--expected-ligand", default=EXPECTED_VALIDATION_LIGAND)
    args = parser.parse_args()
    result = run_stage7_gsk3b_ligand_validation(
        structure_path=args.structure,
        ranking_path=args.ranking,
        selected_pocket_path=args.selected_pocket,
        grid_audit_path=args.grid_audit,
        docking_box_path=args.docking_box,
        grid_csv_path=args.grid_csv,
        report_directory=args.report_directory,
        expected_ligand_residue_name=args.expected_ligand,
    )
    print(f"Summary: {(result.report_directory / 'stage7_summary.md').as_posix()}")
    print(f"Stage 7 passed: {'yes' if result.stage_passed else 'no'}")
    return 0 if result.stage_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
