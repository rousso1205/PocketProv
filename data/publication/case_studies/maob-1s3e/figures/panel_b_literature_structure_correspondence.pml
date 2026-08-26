# Panel B - literature-to-structure correspondence
# Target: maob-1s3e
# Structure: 1S3E
# Generated as publication figure asset only; no scientific inference is performed.
bg_color white
load ../input/1S3E.pdb, protein
hide everything
show cartoon, protein
color gray80, protein
# Literature-supported residue correspondences are shown with mapping status preserved.
# Ambiguous equivalent-chain correspondences are not unique chain assignments.
select literature_correspondence, (chain A and resi 172) or (chain A and resi 188) or (chain A and resi 199) or (chain A and resi 398) or (chain A and resi 84) or (chain B and resi 172) or (chain B and resi 188) or (chain B and resi 199) or (chain B and resi 398) or (chain B and resi 84)
show sticks, literature_correspondence
color red, literature_correspondence
label literature_correspondence and name CA, resn + resi
# CAMERA: set the same camera matrix for panels B-F before rendering.
