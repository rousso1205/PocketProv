from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from binding_pocket.models import CandidatePocket, ParsedStructure


def parse_fpocket_output(output_dir: str | Path, structure: ParsedStructure) -> list[CandidatePocket]:
    """Parse Fpocket pocket info and residue membership files when available.

    Expected files are the standard `*_out/pockets/pocket*_atm.pdb` atom files plus
    an info file containing score, druggability score, volume, and alpha spheres.
    """

    root = Path(output_dir)
    info_text = _read_info_text(root)
    pocket_metadata = _parse_info_metadata(info_text)
    pocket_files = sorted(root.glob("pockets/pocket*_atm.pdb"))

    pockets: list[CandidatePocket] = []
    for atom_file in pocket_files:
        pocket_id_match = re.search(r"pocket(\d+)_atm\.pdb", atom_file.name)
        if not pocket_id_match:
            continue
        pocket_id = int(pocket_id_match.group(1))
        residue_keys = _parse_pocket_residue_keys(atom_file)
        residues = [
            residue
            for residue in structure.residues
            if (residue.chain_id, residue.residue_name, residue.residue_number) in residue_keys
        ]
        if not residues:
            continue

        center = np.mean([residue.center for residue in residues], axis=0)
        radius = max(float(np.linalg.norm(residue.center - center)) for residue in residues)
        metadata = pocket_metadata.get(pocket_id, {})
        pockets.append(
            CandidatePocket(
                pocket_id=pocket_id,
                residues=residues,
                center=center,
                radius_angstrom=radius,
                fpocket_score=metadata.get("fpocket_score"),
                druggability_score=metadata.get("druggability_score"),
                volume=metadata.get("volume"),
                alpha_sphere_count=metadata.get("alpha_sphere_count"),
                pocket_atom_file=str(atom_file),
                component_ids=[pocket_id],
            )
        )

    return pockets


def _read_info_text(root: Path) -> str:
    candidates = list(root.glob("*_info.txt")) + list(root.glob("*.txt"))
    if not candidates:
        return ""
    return candidates[0].read_text(errors="replace")


def _parse_info_metadata(text: str) -> dict[int, dict[str, float | int]]:
    metadata: dict[int, dict[str, float | int]] = {}
    current: int | None = None

    for line in text.splitlines():
        pocket_match = re.search(r"Pocket\s+(\d+)", line, flags=re.IGNORECASE)
        if pocket_match:
            current = int(pocket_match.group(1))
            metadata.setdefault(current, {})
            continue
        if current is None:
            continue

        value_match = re.search(r":\s*(-?\d+(?:\.\d+)?)", line)
        if not value_match:
            continue
        value = float(value_match.group(1))
        normalized = line.lower()
        if "druggability" in normalized:
            metadata[current]["druggability_score"] = value
        elif "score" in normalized:
            metadata[current]["fpocket_score"] = value
        elif "volume" in normalized:
            metadata[current]["volume"] = value
        elif "alpha" in normalized and "sphere" in normalized:
            metadata[current]["alpha_sphere_count"] = int(value)

    return metadata


def _parse_pocket_residue_keys(atom_file: Path) -> set[tuple[str, str, int]]:
    keys: set[tuple[str, str, int]] = set()
    for line in atom_file.read_text(errors="replace").splitlines():
        if not line.startswith(("ATOM", "HETATM")):
            continue
        residue_name = line[17:20].strip().upper()
        chain_id = line[21].strip() or " "
        try:
            residue_number = int(line[22:26])
        except ValueError:
            continue
        keys.add((chain_id, residue_name, residue_number))
    return keys
