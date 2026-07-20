from __future__ import annotations

import json


def build_viewer_html(pdb_text: str, highlighted_residue_numbers: set[int]) -> str:
    residues = sorted(highlighted_residue_numbers)
    pdb_json = json.dumps(pdb_text)
    residues_json = json.dumps(residues)

    return f"""
<div id="viewer" style="width: 100%; height: 540px;"></div>
<script src="https://3Dmol.org/build/3Dmol-min.js"></script>
<script>
const viewer = $3Dmol.createViewer("viewer", {{ backgroundColor: "white" }});
viewer.addModel({pdb_json}, "pdb");
viewer.setStyle({{}}, {{ cartoon: {{ color: "lightgray" }} }});
const residues = {residues_json};
if (residues.length > 0) {{
  viewer.addStyle({{ resi: residues }}, {{ stick: {{ colorscheme: "redCarbon", radius: 0.25 }} }});
  viewer.addStyle({{ resi: residues }}, {{ sphere: {{ color: "red", radius: 0.55, alpha: 0.7 }} }});
}}
viewer.zoomTo();
viewer.render();
</script>
"""
