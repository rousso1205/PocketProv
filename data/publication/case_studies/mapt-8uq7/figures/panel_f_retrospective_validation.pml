# Panel F - retrospective validation
# Target: mapt-8uq7
# Structure: 8UQ7
# Generated as publication figure asset only; no scientific inference is performed.
bg_color white
# Retrospective ligand overlay only. Not production evidence.
load ../input/8UQ7.pdb, protein
hide everything
show cartoon, protein
color gray80, protein
select retrospective_ligand, resn X6R and chain A and resi 401
show sticks, retrospective_ligand
color magenta, retrospective_ligand
label retrospective_ligand, resn + resi
# CAMERA: set the same camera matrix for panels B-F before rendering.
