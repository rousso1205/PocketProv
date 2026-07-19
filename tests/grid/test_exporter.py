from pathlib import Path

from pocket_platform.grid.exporter import export_grid_csv, export_grid_pdb, export_grid_xyz
from pocket_platform.jobs.artifacts import load_manifest
from pocket_platform.schemas.common import AtomCoordinate, FileArtifact, ResidueIdentity
from pocket_platform.schemas.fpocket import FpocketCandidate, FpocketDescriptorSet
from pocket_platform.schemas.grid import GridGenerationResult, GridPoint, GridSpecification
from pocket_platform.schemas.matching import MergeDecision, MergedPocket, PocketMatchMetrics


def test_xyz_export_creates_artifact_and_manifest_entry(tmp_path: Path) -> None:
    job_directory = tmp_path / "jobs" / "job1"
    grid = grid_result("grid1")

    artifact = export_grid_xyz(job_directory=job_directory, grid=grid)

    assert artifact.path == Path("grid/grid1.xyz")
    assert not artifact.path.is_absolute()
    assert (job_directory / artifact.path).read_text(encoding="utf-8").startswith("2\n")
    assert load_manifest(job_directory)[0] == artifact
    assert artifact.sha256 is not None


def test_pdb_like_export(tmp_path: Path) -> None:
    content = grid_result("grid1")
    job_directory = tmp_path / "jobs" / "job1"

    artifact = export_grid_pdb(job_directory=job_directory, grid=content)

    text = (job_directory / artifact.path).read_text(encoding="utf-8")
    assert text.startswith("HETATM")
    assert text.endswith("END\n")


def test_csv_export(tmp_path: Path) -> None:
    job_directory = tmp_path / "jobs" / "job1"

    artifact = export_grid_csv(job_directory=job_directory, grid=grid_result("grid2"))

    text = (job_directory / artifact.path).read_text(encoding="utf-8")
    assert "index,x,y,z,source_alpha_sphere_id" in text
    assert "s1" in text


def grid_result(grid_id: str) -> GridGenerationResult:
    return GridGenerationResult(
        grid_id=grid_id,
        specification=GridSpecification(spacing_angstrom=1.5),
        source_pocket=source_pocket(),
        points=[
            GridPoint(
                coordinate=AtomCoordinate(x=0.0, y=0.0, z=0.0),
                source_alpha_sphere_id="s1",
            ),
            GridPoint(
                coordinate=AtomCoordinate(x=1.0, y=0.0, z=0.0),
                source_alpha_sphere_id="s1",
            ),
        ],
        grid_artifact=FileArtifact(
            path=Path(f"grid/{grid_id}.xyz"),
            artifact_type="xyz",
            provenance="test",
        ),
    )


def source_pocket() -> MergedPocket:
    candidates = [candidate("pocket1"), candidate("pocket2")]
    return MergedPocket(
        merged_id="merged1",
        component_candidates=candidates,
        merge_decision=MergeDecision(
            decision_id="merge1",
            candidate_ids=["pocket1", "pocket2"],
            should_merge=True,
            reason="test",
            spatially_adjacent=True,
            same_literature_pocket=True,
        ),
        metrics=PocketMatchMetrics(
            literature_recall=0.0,
            literature_residue_denominator=0,
            matched_literature_residue_count=0,
            denominator_basis="successfully_mapped_residues",
        ),
    )


def candidate(candidate_id: str) -> FpocketCandidate:
    return FpocketCandidate(
        candidate_id=candidate_id,
        descriptors=FpocketDescriptorSet(descriptor_source_artifact_id="info"),
        residues=[ResidueIdentity(residue_name="LYS", residue_number=85, chain_id="A")],
        alpha_spheres=[],
        pocket_atom_file=FileArtifact(
            path=Path(f"fpocket/{candidate_id}_atm.pdb"),
            artifact_type="pdb",
            provenance="test",
        ),
    )
