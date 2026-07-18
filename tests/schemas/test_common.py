from pathlib import Path

import pytest
from pydantic import ValidationError

from pocket_platform.schemas.common import EvidenceSpan, FileArtifact, ResidueIdentity


def test_confidence_independent_residue_identity_supports_insertion_codes() -> None:
    residue = ResidueIdentity(
        residue_name="ASP",
        residue_number=133,
        chain_id=None,
        insertion_code="A",
    )

    assert residue.chain_id is None
    assert residue.insertion_code == "A"


def test_non_standard_residue_requires_explicit_label() -> None:
    with pytest.raises(ValidationError):
        ResidueIdentity(
            residue_name="MSE",
            residue_number=10,
            is_standard_amino_acid=False,
        )


def test_evidence_span_requires_text_and_valid_offsets() -> None:
    with pytest.raises(ValidationError):
        EvidenceSpan(text="", source_id="paper", start_char=10, end_char=2)


def test_file_artifact_requires_provenance() -> None:
    artifact = FileArtifact(
        path=Path("out/report.json"),
        artifact_type="json",
        provenance="reporter",
    )

    assert artifact.provenance == "reporter"
