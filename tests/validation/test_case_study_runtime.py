from __future__ import annotations

import json
from pathlib import Path

import pytest

from pocket_platform.validation.case_study_runtime import RuntimeRecorder, write_runtime_summary


def test_runtime_recorder_records_success_and_writes_summary(tmp_path: Path) -> None:
    recorder = RuntimeRecorder(target_id="gsk3b-8vme", case_root=tmp_path, input_pdf_count=4)

    result = recorder.run("fixture_stage", lambda: "ok")
    path = write_runtime_summary(tmp_path, recorder.summary(generated_at="2026-08-08T00:00:00Z"))

    assert result == "ok"
    payload = json.loads(path.read_text("utf-8"))
    assert payload["target_id"] == "gsk3b-8vme"
    assert payload["input_pdf_count"] == 4
    assert payload["stage_runtimes"][0]["status"] == "succeeded"


def test_runtime_recorder_records_failure_and_reraises(tmp_path: Path) -> None:
    recorder = RuntimeRecorder(target_id="gsk3b-8vme", case_root=tmp_path, input_pdf_count=4)

    with pytest.raises(ValueError, match="boom"):
        recorder.run("fixture_stage", _raise)

    assert recorder.records[0].status == "failed"
    assert recorder.records[0].warning == "boom"


def _raise() -> None:
    raise ValueError("boom")
