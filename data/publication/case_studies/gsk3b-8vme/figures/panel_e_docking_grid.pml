# Panel E - docking grid
# Target: gsk3b-8vme
# Structure: 8VME
# Generated as publication figure asset only; no scientific inference is performed.
bg_color white
load ../input/8VME.pdb, protein
hide everything
show cartoon, protein
color gray80, protein
load ../grid/grid_points.pdb, grid_points
show spheres, grid_points
color green, grid_points
set sphere_scale, 0.25, grid_points
# CAMERA: set the same camera matrix for panels B-F before rendering.
