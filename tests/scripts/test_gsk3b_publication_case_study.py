from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from pocket_platform.validation.case_study_config import gsk3b_8vme_case_study_config


def test_publication_case_study_cli_can_continue_and_record_runtime(tmp_path: Path) -> None:
    config_path = _write_config(tmp_path)

    result = subprocess.run(
        [
            sys.executable,
            "scripts/run_gsk3b_publication_case_study.py",
            "--config",
            str(config_path),
            "--continue-on-stage-failure",
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert ": failed:" in result.stdout
    assert (tmp_path / "case" / "runtime_summary.json").exists()


def test_publication_case_study_cli_accepts_path_overrides(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    literature = source / "literature"
    literature.mkdir()
    (literature / "article.pdf").write_bytes(b"%PDF-fixture")
    structure = source / "8VME.pdb"
    structure.write_text("HEADER    FIXTURE\n", encoding="utf-8")
    output = tmp_path / "out"

    result = subprocess.run(
        [
            sys.executable,
            "scripts/run_gsk3b_publication_case_study.py",
            "--config",
            str(tmp_path / "missing.json"),
            "--literature-directory",
            str(literature),
            "--structure",
            str(structure),
            "--output-root",
            str(output),
            "--continue-on-stage-failure",
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    payload = json.loads((output / "case_study_config.json").read_text("utf-8"))
    assert payload["structure_path"] == "input/8VME.pdb"
    assert payload["literature_files"] == ["input/article.pdf"]


def _write_config(tmp_path: Path) -> Path:
    case_root = tmp_path / "case"
    case_root.mkdir()
    config = gsk3b_8vme_case_study_config().model_copy(
        update={"case_study_root": "case"},
        deep=True,
    )
    path = case_root / "case_study_config.json"
    path.write_text(config.to_json_text(), encoding="utf-8")
    return path
