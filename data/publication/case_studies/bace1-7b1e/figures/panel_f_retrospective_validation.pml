# Panel F - retrospective validation
# Target: bace1-7b1e
# Structure: 7B1E
# Generated as publication figure asset only; no scientific inference is performed.
bg_color white
# Retrospective ligand overlay only. Not production evidence.
load ../input/7B1E.pdb, protein
hide everything
show cartoon, protein
color gray80, protein
select retrospective_ligand, resn SKW and chain A and resi 501
show sticks, retrospective_ligand
color magenta, retrospective_ligand
label retrospective_ligand, resn + resi
# CAMERA: set the same camera matrix for panels B-F before rendering.
