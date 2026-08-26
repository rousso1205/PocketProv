# Panel B - literature-to-structure correspondence
# Target: mapt-8uq7
# Structure: 8UQ7
# Generated as publication figure asset only; no scientific inference is performed.
bg_color white
load ../input/8UQ7.pdb, protein
hide everything
show cartoon, protein
color gray80, protein
# Literature-supported residue correspondences are shown with mapping status preserved.
# Ambiguous equivalent-chain correspondences are not unique chain assignments.
select literature_correspondence, (chain A and resi 340) or (chain A and resi 341) or (chain A and resi 351) or (chain A and resi 353) or (chain A and resi 358) or (chain A and resi 360) or (chain B and resi 340) or (chain B and resi 341) or (chain B and resi 351) or (chain B and resi 353) or (chain B and resi 358) or (chain B and resi 360) or (chain C and resi 340) or (chain C and resi 341) or (chain C and resi 351) or (chain C and resi 353) or (chain C and resi 358) or (chain C and resi 360) or (chain D and resi 340) or (chain D and resi 341) or (chain D and resi 351) or (chain D and resi 353) or (chain D and resi 358) or (chain D and resi 360) or (chain E and resi 340) or (chain E and resi 341) or (chain E and resi 351) or (chain E and resi 353) or (chain E and resi 358) or (chain E and resi 360) or (chain F and resi 340) or (chain F and resi 341) or (chain F and resi 351) or (chain F and resi 353) or (chain F and resi 358) or (chain F and resi 360)
show sticks, literature_correspondence
color red, literature_correspondence
label literature_correspondence and name CA, resn + resi
# CAMERA: set the same camera matrix for panels B-F before rendering.
