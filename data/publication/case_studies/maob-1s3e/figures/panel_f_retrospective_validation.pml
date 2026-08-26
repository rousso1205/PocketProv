# Panel F - retrospective validation
# Target: maob-1s3e
# Structure: 1S3E
# Generated as publication figure asset only; no scientific inference is performed.
bg_color white
# Retrospective ligand overlay only. Not production evidence.
load ../input/1S3E.pdb, protein
hide everything
show cartoon, protein
color gray80, protein
select retrospective_ligand, resn RHP and chain A and resi 601
show sticks, retrospective_ligand
color magenta, retrospective_ligand
label retrospective_ligand, resn + resi
# CAMERA: set the same camera matrix for panels B-F before rendering.
