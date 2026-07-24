from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from pocket_platform.config import AppSettings
from pocket_platform.exceptions import PocketPlatformError
from pocket_platform.ui.preflight import UiPreflightResult, run_ui_preflight
from pocket_platform.ui.report_loader import (
    ReportLoadError,
    artifact_links,
    load_json,
    load_markdown,
    policy_summaries_from_stage9h,
    posthoc_summaries_from_stage9i,
    stage8_summary_from_directory,
)
from pocket_platform.ui.visualization import ViewerOptions, build_pocket_viewer_html
from pocket_platform.ui.visualization import load_retrospective_ligand_atoms
from pocket_platform.validation.stage8 import (
    Stage8TargetConfig,
    run_stage8_end_to_end_validation,
)


REPOSITORY_ROOT = Path(__file__).resolve().parent
DEFAULT_STAGE9H_DIR = (
    REPOSITORY_ROOT
    / "data"
    / "benchmark"
    / "pilot-real"
    / "results"
    / "stage9h"
    / "stage9h-real-three-target-policy-benchmark"
)
DEFAULT_STAGE9I_DIR = (
    REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "results" / "stage9i"
)
FROZEN_TARGETS = {
    "GSK3B / 6AE3": (
        "gsk3b-6ae3",
        "kinase",
        REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "targets" / "gsk3b-6ae3" / "frozen" / "stage8",
        REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "targets" / "gsk3b-6ae3" / "structure" / "6AE3.pdb",
        REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "targets" / "gsk3b-6ae3" / "validation" / "posthoc_validation.json",
    ),
    "DHODH / 6OC0": (
        "dhodh-6oc0",
        "enzyme",
        REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "targets" / "dhodh-6oc0" / "frozen" / "stage8",
        REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "targets" / "dhodh-6oc0" / "structure" / "6OC0.pdb",
        REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "targets" / "dhodh-6oc0" / "validation" / "posthoc_validation.json",
    ),
    "ADRB2 / 3SN6": (
        "adrb2-3sn6",
        "gpcr",
        REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "targets" / "gpcr-pending" / "frozen" / "stage8",
        REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "targets" / "gpcr-pending" / "structure" / "3SN6.pdb",
        REPOSITORY_ROOT / "data" / "benchmark" / "pilot-real" / "targets" / "gpcr-pending" / "validation" / "posthoc_validation.json",
    ),
}


def main() -> None:
    st.set_page_config(page_title="Pocket Platform MVP", layout="wide")
    st.title("Pocket Platform")
    st.caption(
        "Local, auditable literature-guided binding-pocket prioritization. "
        "Fpocket supplies geometry; literature evidence prioritizes and audits candidates."
    )
    _global_warnings()
    mode = st.sidebar.radio(
        "Mode",
        [
            "Run local analysis",
            "Review frozen benchmark",
            "Review post-hoc validation",
        ],
    )
    if mode == "Run local analysis":
        _run_local_analysis_view()
    elif mode == "Review frozen benchmark":
        _frozen_benchmark_view()
    else:
        _posthoc_validation_view()


def _global_warnings() -> None:
    with st.expander("Scientific guardrails", expanded=False):
        st.markdown(
            "\n".join(
                [
                    "- Ranking scores are scores, not probabilities.",
                    "- Bound ligands are retrospective validation labels only.",
                    "- The LLM does not directly predict 3D cavities.",
                    "- Fpocket alpha spheres are the production geometry source.",
                    "- Missing values mean unavailable, not zero.",
                    "- Human scientific review remains required.",
                ]
            )
        )


def _run_local_analysis_view() -> None:
    st.subheader("Run Local Analysis")
    st.info(
        "This MVP run surface uses the existing Stage 8 production-compatible wrapper. "
        "The current wrapper accepts one PDF and one PDB structure."
    )
    _launch_instructions()
    left, right = st.columns([0.38, 0.62])
    with left:
        target_name = st.text_input("Target name", value="")
        gene_symbol = st.text_input("Gene symbol", value="")
        uniprot_id = st.text_input("UniProt accession", value="")
        aliases_text = st.text_area("Aliases, one per line", value="")
        expected_residues_text = st.text_area(
            "Optional post-hoc expected residues, one per line",
            value="",
            help="Retrospective validation only. These do not influence ranking.",
        )
        pdf_upload = st.file_uploader("Scientific paper PDF", type=["pdf"])
        pdb_upload = st.file_uploader("Protein structure PDB", type=["pdb"])
        report_directory_text = st.text_input(
            "Report directory",
            value="data/local_runs/streamlit-stage8",
        )
        check_button = st.button("Check services only")
        run_button = st.button("Run analysis", type="primary")
    with right:
        st.markdown("### Expected outputs")
        st.markdown(
            "- preflight report\n"
            "- pipeline state\n"
            "- job manifest\n"
            "- Stage 8 metrics and summary\n"
            "- complete JSON/Markdown reports\n"
            "- grid artifacts when generation succeeds"
        )

    if not check_button and not run_button:
        return
    if run_button and not target_name.strip():
        st.error("Target name is required.")
        return
    if pdf_upload is None or pdb_upload is None:
        st.error("Please provide both a PDF and a PDB file.")
        return

    report_directory = (REPOSITORY_ROOT / report_directory_text).resolve()
    with tempfile.TemporaryDirectory() as tmpdir:
        temporary = Path(tmpdir)
        pdf_path = temporary / _safe_upload_name(pdf_upload.name, "input.pdf")
        pdb_path = temporary / _safe_upload_name(pdb_upload.name, "structure.pdb")
        pdf_path.write_bytes(pdf_upload.getbuffer())
        pdb_path.write_bytes(pdb_upload.getbuffer())
        if check_button:
            with st.spinner("Checking inputs and local services."):
                preflight = run_ui_preflight(
                    pdf_path=pdf_path,
                    structure_path=pdb_path,
                    report_directory=report_directory,
                    settings=AppSettings(),
                )
            _render_preflight(preflight)
            return

        target_config = Stage8TargetConfig(
            target_name=target_name.strip(),
            gene_symbol=gene_symbol.strip() or None,
            uniprot_id=uniprot_id.strip() or None,
            target_aliases=_lines(aliases_text),
            expected_residues=tuple(_lines(expected_residues_text)),
        )
        with st.spinner("Running local analysis. This can take several minutes."):
            try:
                result = run_stage8_end_to_end_validation(
                    pdf_path=pdf_path,
                    structure_path=pdb_path,
                    report_directory=report_directory,
                    target_config=target_config,
                    settings=AppSettings(),
                )
            except PocketPlatformError as error:
                st.error(f"Analysis failed: {error}")
                return
    _render_stage8_result(report_directory, result.stage_passed)


def _launch_instructions() -> None:
    with st.expander("Launch instructions", expanded=False):
        st.code(
            'cd /d "C:\\Users\\ROUSSO\\Documents\\binding pocket"\n'
            ".\\.venv\\Scripts\\python.exe -m streamlit run app.py --server.port 8502",
            language="cmd",
        )
        st.caption("Open http://localhost:8502 after Streamlit starts.")


def _render_preflight(preflight: UiPreflightResult) -> None:
    if preflight.passed:
        st.success("Preflight passed. No scientific job was created.")
    else:
        st.error("Preflight failed. No scientific job was created.")
    st.dataframe(
        pd.DataFrame([row.model_dump() for row in preflight.rows]),
        width="stretch",
        hide_index=True,
    )


def _frozen_benchmark_view() -> None:
    st.subheader("Frozen Three-Target Benchmark")
    rows = []
    for label, (target_id, target_class, directory, _, _) in FROZEN_TARGETS.items():
        try:
            rows.append(stage8_summary_from_directory(target_id, directory, target_class=target_class))
        except ReportLoadError as error:
            st.warning(f"{label}: {error}")
    if rows:
        st.dataframe(
            pd.DataFrame([row.model_dump() for row in rows]),
            width="stretch",
            hide_index=True,
        )
    st.markdown("### Stage 9h policy comparison")
    try:
        policy_rows = policy_summaries_from_stage9h(DEFAULT_STAGE9H_DIR)
        st.dataframe(
            pd.DataFrame([row.model_dump() for row in policy_rows]),
            width="stretch",
            hide_index=True,
        )
    except ReportLoadError as error:
        st.warning(str(error))

    selected = st.selectbox("Open frozen Stage 8 summary", list(FROZEN_TARGETS))
    target_id, _, directory, structure_path, validation_metadata_path = FROZEN_TARGETS[selected]
    summary_path = directory / "stage8_summary.md"
    if summary_path.exists():
        st.markdown(load_markdown(summary_path))
    st.caption(f"Target ID: {target_id}")
    _frozen_viewer(directory, structure_path, validation_metadata_path)


def _frozen_viewer(
    report_directory: Path,
    structure_path: Path,
    validation_metadata_path: Path,
) -> None:
    st.markdown("### 3D selected-pocket viewer")
    st.caption(
        "Predicted geometry, literature evidence, and grid points are visualized as "
        "separate layers. Retrospective ligands are optional post-hoc overlays only."
    )
    show_viewer = st.checkbox("Show 3D viewer", value=False)
    if not show_viewer:
        return
    show_retrospective_ligand = st.checkbox(
        "Show retrospective ligand (post-hoc only)",
        value=False,
    )
    try:
        complete_report = load_json(report_directory / "complete_report.json")
        pdb_text = structure_path.read_text(encoding="utf-8", errors="replace")
        ligand_atoms = None
        ligand_warnings: list[str] = []
        if show_retrospective_ligand:
            try:
                ligand_metadata = load_json(validation_metadata_path)
                ligand_result = load_retrospective_ligand_atoms(
                    pdb_text=pdb_text,
                    metadata=ligand_metadata,
                )
                ligand_atoms = ligand_result.atoms
                ligand_warnings = ligand_result.warnings
            except ReportLoadError as error:
                ligand_warnings = [f"retrospective_ligand_metadata_unavailable: {error}"]
        viewer = build_pocket_viewer_html(
            pdb_text=pdb_text,
            complete_report=complete_report,
            options=ViewerOptions(show_retrospective_ligand=show_retrospective_ligand),
            retrospective_ligand_atoms=ligand_atoms,
        )
        viewer.warnings.extend(ligand_warnings)
    except (OSError, ReportLoadError) as error:
        st.warning(f"Viewer unavailable: {error}")
        return
    if viewer.warnings:
        st.warning("; ".join(viewer.warnings))
    st.caption(f"Selected result: {viewer.selected_result_id or 'unavailable'}")
    st.dataframe(
        pd.DataFrame(
            [{"layer": key, "rendered_count": value} for key, value in viewer.layer_counts.items()]
        ),
        width="stretch",
        hide_index=True,
    )
    st.iframe(viewer.html, height=590)


def _posthoc_validation_view() -> None:
    st.subheader("Stage 9i Post-hoc Validation")
    st.warning(
        "These metrics are retrospective only. They did not influence production "
        "matching, ranking, policy decisions, or grid generation."
    )
    try:
        rows = posthoc_summaries_from_stage9i(DEFAULT_STAGE9I_DIR)
        st.dataframe(
            pd.DataFrame([row.model_dump() for row in rows]),
            width="stretch",
            hide_index=True,
        )
        summary_path = DEFAULT_STAGE9I_DIR / "posthoc_validation_summary.md"
        if summary_path.exists():
            st.markdown(load_markdown(summary_path))
    except ReportLoadError as error:
        st.warning(str(error))


def _render_stage8_result(report_directory: Path, stage_passed: bool) -> None:
    st.success("Analysis completed technically.")
    if stage_passed:
        st.success("Strict Stage 8 scientific validation passed.")
    else:
        st.warning(
            "Strict Stage 8 scientific validation did not pass. Review rankable "
            "geometric candidates and warnings before interpreting the result."
        )
    metrics_path = report_directory / "stage8_metrics.json"
    summary_path = report_directory / "stage8_summary.md"
    if summary_path.exists():
        st.markdown(load_markdown(summary_path))
    if metrics_path.exists():
        metrics = load_markdown(metrics_path)
        st.download_button(
            "Download stage8_metrics.json",
            data=metrics,
            file_name="stage8_metrics.json",
            mime="application/json",
        )
    links = artifact_links(report_directory)
    if links:
        st.markdown("### Report artifact browser")
        st.dataframe(pd.DataFrame(links), width="stretch", hide_index=True)


def _lines(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip()]


def _safe_upload_name(name: str | None, fallback: str) -> str:
    if not name:
        return fallback
    cleaned = Path(name).name
    return cleaned or fallback


if __name__ == "__main__":
    main()
