from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import numpy as np
from Bio.PDB import PDBParser

from binding_pocket.models import ParsedStructure, StructureResidue


def parse_pdb(path: str | Path) -> ParsedStructure:
    parser = PDBParser(QUIET=True)
    structure = parser.get_structure(Path(path).stem, str(path))
    model = next(structure.get_models())

    residues: list[StructureResidue] = []
    chain_counts: dict[str, int] = defaultdict(int)

    for chain in model:
        for residue in chain:
            hetflag, resseq, icode = residue.id
            if hetflag.strip():
                continue

            atoms = [atom.coord for atom in residue.get_atoms()]
            if not atoms:
                continue

            center = np.mean(np.asarray(atoms, dtype=float), axis=0)
            chain_counts[chain.id] += 1
            residues.append(
                StructureResidue(
                    chain_id=chain.id,
                    residue_name=residue.resname.upper(),
                    residue_number=int(resseq),
                    insertion_code=str(icode).strip(),
                    center=center,
                )
            )

    return ParsedStructure(
        pdb_id=Path(path).stem,
        chains=dict(chain_counts),
        residues=residues,
    )
