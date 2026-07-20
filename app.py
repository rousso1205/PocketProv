from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from binding_pocket.literature.extractor import RegexResidueExtractor
from binding_pocket.literature.pdf_reader import extract_text_from_upload
from binding_pocket.pockets.clustering import cluster_candidate_pockets
from binding_pocket.pockets.fpocket_parser import parse_fpocket_output
from binding_pocket.pockets.matcher import rank_pockets_from_mapping
from binding_pocket.pockets.merger import consider_fragment_merges
from binding_pocket.report.writer import build_report
from binding_pocket.structure.pdb_parser import parse_pdb
from binding_pocket.structure.residue_mapper import map_literature_residues, mapped_literature_keys
from binding_pocket.visualization.viewer import build_viewer_html


st.set_page_config(page_title="Binding Pocket MVP", layout="wide")

st.title("Literature-Driven Binding Pocket MVP")

with st.sidebar:
    st.header("Inputs")
    protein_name = st.text_input("Protein name", value="")
    pdb_upload = st.file_uploader("Protein structure (.pdb)", type=["pdb"])
    paper_uploads = st.file_uploader(
        "Papers (.pdf or .txt)",
        type=["pdf", "txt"],
        accept_multiple_files=True,
    )
    cluster_radius = st.slider("Candidate pocket radius (A)", 4.0, 14.0, 8.0, 0.5)
    fpocket_output_dir = st.text_input("Optional Fpocket output directory", value="")
    run_button = st.button("Analyze", type="primary")


st.caption(
    "This local MVP uses regex residue extraction and coordinate clustering. "
    "Fpocket and LLM extraction can be added once the workflow is proven."
)

if not run_button:
    st.info("Upload a PDB file and at least one paper, then run the analysis.")
    st.stop()

if pdb_upload is None:
    st.error("Please upload a PDB file.")
    st.stop()

if not paper_uploads:
    st.error("Please upload at least one PDF or text paper.")
    st.stop()

with tempfile.TemporaryDirectory() as tmpdir:
    tmp_path = Path(tmpdir)
    pdb_path = tmp_path / pdb_upload.name
    pdb_path.write_bytes(pdb_upload.getbuffer())

    structure = parse_pdb(pdb_path)
    extractor = RegexResidueExtractor()

    extracted_residues = []
    rejected_residues = []
    paper_summaries = []
    for upload in paper_uploads:
        text = extract_text_from_upload(upload)
        extraction = extractor.extract_with_audit(
            text,
            source=upload.name,
            target=protein_name or None,
        )
        extracted_residues.extend(extraction.retained_residues)
        rejected_residues.extend(extraction.rejected_residues)
        paper_summaries.append(
            {
                "paper": upload.name,
                "characters": len(text),
                "retained_residue_mentions": len(extraction.retained_residues),
                "rejected_residue_mentions": len(extraction.rejected_residues),
            }
        )

    mapping_records = map_literature_residues(extracted_residues, structure)
    literature_keys = mapped_literature_keys(mapping_records)

    candidate_pockets = []
    if fpocket_output_dir:
        candidate_pockets = parse_fpocket_output(fpocket_output_dir, structure)

    pocket_source = "Fpocket" if candidate_pockets else "coordinate clustering fallback"
    if not candidate_pockets:
        candidate_pockets = cluster_candidate_pockets(
            structure.residues,
            radius_angstrom=cluster_radius,
        )

    candidates_with_merges, merge_considerations = consider_fragment_merges(
        candidate_pockets,
        literature_keys,
    )
    ranked = rank_pockets_from_mapping(candidates_with_merges, mapping_records)
    report = build_report(
        target=protein_name or pdb_upload.name,
        structure=structure,
        extracted_residues=extracted_residues,
        rejected_residues=rejected_residues,
        mapping_records=mapping_records,
        pockets=ranked,
        paper_summaries=paper_summaries,
        merged_candidates_considered=merge_considerations,
    )

    left, right = st.columns([0.45, 0.55])

    with left:
        st.subheader("Structure")
        st.metric("Chains", len(structure.chains))
        st.metric("Residues", len(structure.residues))
        st.dataframe(
            pd.DataFrame(
                [
                    {"chain": chain, "residues": count}
                    for chain, count in structure.chains.items()
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

        st.subheader("Literature Residues")
        residue_rows = [mention.model_dump() for mention in extracted_residues]
        st.dataframe(pd.DataFrame(residue_rows), use_container_width=True, hide_index=True)
        st.caption(f"Pocket source: {pocket_source}")

        st.subheader("Residue Mapping")
        mapping_rows = [record.model_dump() for record in mapping_records]
        st.dataframe(pd.DataFrame(mapping_rows), use_container_width=True, hide_index=True)

        with st.expander("Rejected residues"):
            rejected_rows = [residue.model_dump() for residue in rejected_residues]
            st.dataframe(pd.DataFrame(rejected_rows), use_container_width=True, hide_index=True)

        st.download_button(
            "Download JSON report",
            data=json.dumps(report, indent=2),
            file_name="binding_pocket_report.json",
            mime="application/json",
        )

    with right:
        st.subheader("Ranked Candidate Pockets")
        pocket_rows = [pocket.to_row() for pocket in ranked]
        st.dataframe(pd.DataFrame(pocket_rows), use_container_width=True, hide_index=True)

        highlighted = {
            residue.residue_number
            for pocket in ranked[:1]
            for residue in pocket.matched_residues
        }
        viewer_html = build_viewer_html(pdb_path.read_text(), highlighted)
        components.html(viewer_html, height=560)
