# Panel B - literature-to-structure correspondence
# Target: bace1-7b1e
# Structure: 7B1E
# Generated as publication figure asset only; no scientific inference is performed.
bg_color white
load ../input/7B1E.pdb, protein
hide everything
show cartoon, protein
color gray80, protein
# Literature-supported residue correspondences are shown with mapping status preserved.
# Ambiguous equivalent-chain correspondences are not unique chain assignments.
select literature_correspondence, (chain A and resi 1) or (chain A and resi 145) or (chain A and resi 146) or (chain A and resi 147) or (chain A and resi 175) or (chain A and resi 176) or (chain A and resi 177) or (chain A and resi 178) or (chain A and resi 2) or (chain A and resi 228) or (chain A and resi 3) or (chain A and resi 32) or (chain A and resi 86) or (chain A and resi 87) or (chain A and resi 88) or (chain A and resi 89) or (chain A and resi 90) or (chain A and resi 91) or (chain A and resi 92) or (chain A and resi 93)
show sticks, literature_correspondence
color red, literature_correspondence
label literature_correspondence and name CA, resn + resi
# CAMERA: set the same camera matrix for panels B-F before rendering.
