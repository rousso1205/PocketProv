from __future__ import annotations

import csv
import json
from pathlib import Path

from pocket_platform.config import AppSettings, FileInputSettings
from pocket_platform.fpocket.parser import FpocketParseResult
from pocket_platform.fpocket.runner import FpocketExecutionResult
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import (
    AlphaSphere,
    FpocketCandidate,
    FpocketDescriptorSet,
    FpocketRunResult,
)
from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config
from pocket_platform.validation.case_study_fpocket import run_case_study_fpocket_export


class FixtureFpocketRunner:
    def __init__(self, candidates: list[FpocketCandidate]) -> None:
        self.candidates = candidates
        self.calls = 0

    def run(self, *, job_id: str, structure_artifact: FileArtifact) -> FpocketExecutionResult:
        self.calls += 1
        output = FileArtifact(
            path=Path("fpocket") / "fixture_out",
            artifact_type="fpocket_output_directory",
            provenance="fixture fpocket output",
            artifact_id="fpocket:fixture:output",
        )
        run_result = FpocketRunResult(
            command=["fpocket", "-f", structure_artifact.path.as_posix()],
            return_code=0,
            output_directory=output,
            candidates=self.candidates,
        )
        parse_result = FpocketParseResult(
            candidates=self.candidates,
            source_files=[output],
            warnings=[],
        )
        return FpocketExecutionResult(
            run_result=run_result,
            parse_result=parse_result,
            duration_seconds=1.25,
        )


def test_exports_multiple_candidates_and_preserves_native_rank(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    runner = FixtureFpocketRunner([_candidate("pocket2"), _candidate("pocket1", score=9.0)])

    result = run_case_study_fpocket_export(
        config_path=config_path,
        settings=_settings(tmp_path),
        fpocket_runner=runner,
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert runner.calls == 1
    assert [candidate.pocket_id for candidate in result.candidates] == ["pocket1", "pocket2"]
    assert [candidate.native_fpocket_rank for candidate in result.candidates] == [1, 2]
    assert result.summary.total_pockets_detected == 2
    assert result.summary.highest_native_fpocket_score == 9.0


def test_descriptors_residues_and_missing_values_are_exported(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    candidate = _candidate(
        "pocket1",
        score=4.2,
        druggability=0.7,
        volume=120.0,
        mean_radius=None,
        residues=[_residue("A", "LYS", 85), _residue("B", "ASP", 133, "A")],
    )

    result = run_case_study_fpocket_export(
        config_path=config_path,
        settings=_settings(tmp_path),
        fpocket_runner=FixtureFpocketRunner([candidate]),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    exported = result.candidates[0]
    assert exported.fpocket_score == 4.2
    assert exported.druggability_score == 0.7
    assert exported.volume == 120.0
    assert exported.mean_alpha_sphere_radius is None
    assert exported.polarity_score is None
    assert exported.pocket_residue_count == 2
    assert exported.pocket_residues[1].chain_id == "B"
    assert exported.pocket_residues[1].insertion_code == "A"
    assert exported.pocket_residues[1].normalized_structure_residue_identifier == "B:ASP:133A"


def test_centroid_is_deterministically_derived_from_alpha_spheres(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    candidate = _candidate(
        "pocket1",
        alpha_spheres=[
            _sphere("pocket1:sphere:1", 0.0, 0.0, 0.0, 2.0),
            _sphere("pocket1:sphere:2", 2.0, 4.0, 6.0, 4.0),
        ],
    )

    result = run_case_study_fpocket_export(
        config_path=config_path,
        settings=_settings(tmp_path),
        fpocket_runner=FixtureFpocketRunner([candidate]),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    centroid = result.candidates[0].centroid
    assert centroid is not None
    assert centroid.x == 1.0
    assert centroid.y == 2.0
    assert centroid.z == 3.0
    assert result.candidates[0].centroid_source == "alpha_sphere_derived"


def test_alpha_sphere_exports_remain_pocket_specific(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)

    result = run_case_study_fpocket_export(
        config_path=config_path,
        settings=_settings(tmp_path),
        fpocket_runner=FixtureFpocketRunner([_candidate("pocket1"), _candidate("pocket2")]),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    paths = [candidate.alpha_sphere_file for candidate in result.candidates]
    assert paths == [
        "fpocket/alpha_spheres/pocket1_alpha_spheres.json",
        "fpocket/alpha_spheres/pocket2_alpha_spheres.json",
    ]
    pocket1 = json.loads((tmp_path / "case" / paths[0]).read_text(encoding="utf-8"))
    pocket2 = json.loads((tmp_path / "case" / paths[1]).read_text(encoding="utf-8"))
    assert pocket1["alpha_spheres"][0]["sphere_id"].startswith("pocket1:")
    assert pocket2["alpha_spheres"][0]["sphere_id"].startswith("pocket2:")


def test_summary_statistics_reconcile_with_candidates(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    candidates = [
        _candidate("pocket1", score=1.0, druggability=0.2, volume=100.0),
        _candidate("pocket2", score=3.0, druggability=0.8, volume=300.0),
        _candidate("pocket3", score=2.0, druggability=None, volume=200.0),
    ]

    result = run_case_study_fpocket_export(
        config_path=config_path,
        settings=_settings(tmp_path),
        fpocket_runner=FixtureFpocketRunner(candidates),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    summary = result.summary
    assert summary.total_pockets_detected == 3
    assert summary.total_pockets_parsed_successfully == 3
    assert summary.highest_native_fpocket_score == 3.0
    assert summary.highest_druggability_score == 0.8
    assert summary.pocket_with_largest_volume == "pocket2"
    assert summary.median_pocket_volume == 200.0
    assert summary.total_alpha_spheres_across_all_candidates == 6


def test_csv_outputs_and_relative_paths(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)

    run_case_study_fpocket_export(
        config_path=config_path,
        settings=_settings(tmp_path),
        fpocket_runner=FixtureFpocketRunner([_candidate("pocket1")]),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    candidates_json = (tmp_path / "case" / "fpocket" / "fpocket_candidates.json").read_text(
        encoding="utf-8"
    )
    assert str(tmp_path).replace("\\", "/") not in candidates_json.replace("\\", "/")
    rows = list(
        csv.DictReader(
            (tmp_path / "case" / "fpocket" / "pocket_residues.csv")
            .read_text(encoding="utf-8")
            .splitlines()
        )
    )
    assert rows[0]["pocket_id"] == "pocket1"
    assert rows[0]["normalized_structure_residue_identifier"] == "A:LYS:85"


def test_literature_and_mapping_files_are_not_required_or_consulted(tmp_path: Path) -> None:
    config_path = _write_case(tmp_path)
    _write_irrelevant_evidence_files(tmp_path, marker="first")
    first = run_case_study_fpocket_export(
        config_path=config_path,
        settings=_settings(tmp_path),
        fpocket_runner=FixtureFpocketRunner([_candidate("pocket1")]),
        generated_at="2026-08-08T00:00:00+00:00",
        overwrite=True,
    )
    _write_irrelevant_evidence_files(tmp_path, marker="changed")
    second = run_case_study_fpocket_export(
        config_path=config_path,
        settings=_settings(tmp_path),
        fpocket_runner=FixtureFpocketRunner([_candidate("pocket1")]),
        generated_at="2026-08-08T00:00:00+00:00",
        overwrite=True,
    )

    assert first.candidates == second.candidates
    assert first.summary.total_pockets_detected == second.summary.total_pockets_detected


def test_ligand_reference_validation_is_not_consulted_and_frozen_outputs_unchanged(
    tmp_path: Path,
) -> None:
    frozen_summary = Path(
        "data/benchmark/alzheimers-8/targets/gsk3b/stage8/stage8_summary.md"
    )
    before = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    config_path = _write_case(tmp_path)
    validation_dir = tmp_path / "case" / "validation"
    validation_dir.mkdir()
    (validation_dir / "validation_reference.json").write_text(
        json.dumps({"known_ligand_resnames": ["LIG"]}),
        encoding="utf-8",
    )

    result = run_case_study_fpocket_export(
        config_path=config_path,
        settings=_settings(tmp_path),
        fpocket_runner=FixtureFpocketRunner([_candidate("pocket1")]),
        generated_at="2026-08-08T00:00:00+00:00",
    )

    assert result.summary.fpocket_execution_success is True
    serialized = (tmp_path / "case" / "fpocket" / "fpocket_summary.json").read_text(
        encoding="utf-8"
    )
    assert "known_ligand_resnames" not in serialized
    after = frozen_summary.read_text(encoding="utf-8") if frozen_summary.exists() else None
    assert after == before


def _write_case(tmp_path: Path) -> Path:
    case_root = tmp_path / "case"
    (case_root / "input").mkdir(parents=True)
    config = gsk3b_8vme_case_study_config().model_copy(
        update={
            "case_study_root": "case",
            "structure_path": "input/8VME.pdb",
        }
    )
    config_path = case_root / "case_study_config.json"
    config_path.write_text(config.to_json_text(), encoding="utf-8")
    (case_root / "input" / "8VME.pdb").write_text(_pdb_text(), encoding="utf-8")
    return config_path


def _settings(tmp_path: Path) -> AppSettings:
    return AppSettings(file_inputs=FileInputSettings(job_root_directory=tmp_path / "runs"))


def _candidate(
    candidate_id: str,
    *,
    score: float | None = 5.0,
    druggability: float | None = 0.6,
    volume: float | None = 100.0,
    mean_radius: float | None = 3.0,
    residues: list[ResidueIdentity] | None = None,
    alpha_spheres: list[AlphaSphere] | None = None,
) -> FpocketCandidate:
    missing = {
        name: "descriptor not present in fixture"
        for name, value in {
            "score": score,
            "druggability_score": druggability,
            "volume": volume,
            "mean_alpha_sphere_radius": mean_radius,
        }.items()
        if value is None
    }
    spheres = alpha_spheres or [
        _sphere(f"{candidate_id}:sphere:1", 1.0, 2.0, 3.0, 2.0),
        _sphere(f"{candidate_id}:sphere:2", 2.0, 3.0, 4.0, 4.0),
    ]
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(
            score=score,
            druggability_score=druggability,
            volume=volume,
            alpha_sphere_count=len(spheres),
            mean_alpha_sphere_radius=mean_radius,
            descriptor_source_artifact_id="fpocket:info",
            missing_descriptor_reasons=missing,
        ),
        residues=residues or [_residue("A", "LYS", 85)],
        alpha_spheres=spheres,
        pocket_atom_file=FileArtifact(
            path=Path("fpocket") / f"{candidate_id}_atm.pdb",
            artifact_type="fpocket_pocket_atoms",
            provenance="fixture pocket atom file",
            artifact_id=f"fpocket:{candidate_id}:atoms",
        ),
        source_files=[
            FileArtifact(
                path=Path("fpocket") / f"{candidate_id}_vert.pqr",
                artifact_type="fpocket_alpha_spheres",
                provenance="fixture vertex file",
                artifact_id=f"fpocket:{candidate_id}:vertices",
            )
        ],
    )


def _residue(
    chain_id: str,
    residue_name: str,
    residue_number: int,
    insertion_code: str | None = None,
) -> ResidueIdentity:
    return ResidueIdentity(
        chain_id=chain_id,
        residue_name=residue_name,
        residue_number=residue_number,
        insertion_code=insertion_code,
    )


def _sphere(
    sphere_id: str,
    x: float,
    y: float,
    z: float,
    radius: float,
) -> AlphaSphere:
    return AlphaSphere(
        sphere_id=sphere_id,
        center=AtomCoordinate(x=x, y=y, z=z, atom_name="AS"),
        radius_angstrom=radius,
    )


def _write_irrelevant_evidence_files(tmp_path: Path, *, marker: str) -> None:
    for directory_name, filename in (
        ("evidence", "literature_evidence.json"),
        ("mapping", "residue_mapping.json"),
    ):
        directory = tmp_path / "case" / directory_name
        directory.mkdir(exist_ok=True)
        (directory / filename).write_text(json.dumps({"marker": marker}), encoding="utf-8")


def _pdb_text() -> str:
    return "\n".join(
        [
            "HEADER    TEST STRUCTURE",
            "ATOM      1  N   LYS A  85       1.000   2.000   3.000  1.00 20.00           N",
            "ATOM      2  CA  LYS A  85       2.000   3.000   4.000  1.00 20.00           C",
            "ATOM      3  C   LYS A  85       3.000   4.000   5.000  1.00 20.00           C",
            "ATOM      4  O   LYS A  85       4.000   5.000   6.000  1.00 20.00           O",
            "HETATM    5  C1  LIG A 900     999.000 999.000 999.000  1.00 20.00           C",
            "END",
        ]
    )
