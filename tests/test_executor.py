from __future__ import annotations

import json
from pathlib import Path

import pytest

from syscallfuzz.domain.models import ExecutorRunRequest
from syscallfuzz.executor import DryRunExecutor, ExecutorError, request_from_manifest_payload


def test_dry_run_executor_writes_summary_without_executing_cases(tmp_path: Path) -> None:
    request = ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="runs/test",
        max_cases=1000,
        per_case_timeout_ms=250,
        dry_run=True,
    )

    result = DryRunExecutor(artifact_base=tmp_path).run(request)
    summary = json.loads(Path(result.summary_path).read_text(encoding="utf-8"))

    assert result.executed_cases == 0
    assert summary["executed_cases"] == 0
    assert summary["timed_out_cases"] == 0
    assert summary["planned_cases"] == 1000
    assert summary["per_case_timeout_ms"] == 250
    assert Path(result.artifact_root) == tmp_path / "runs" / "test"


def test_dry_run_executor_refuses_real_execution(tmp_path: Path) -> None:
    request = ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="runs/test",
        max_cases=1000,
        per_case_timeout_ms=250,
        dry_run=False,
    )

    with pytest.raises(ExecutorError, match="out of scope"):
        DryRunExecutor(artifact_base=tmp_path).run(request)

    assert not (tmp_path / "runs").exists()


def test_dry_run_executor_rejects_artifact_root_that_escapes_base(tmp_path: Path) -> None:
    request = ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="../outside",
        max_cases=1000,
        per_case_timeout_ms=250,
        dry_run=True,
    )

    with pytest.raises(ExecutorError, match="escapes artifact base"):
        DryRunExecutor(artifact_base=tmp_path).run(request)

    assert not (tmp_path.parent / "outside").exists()


def test_dry_run_executor_rejects_absolute_artifact_root_without_base(tmp_path: Path) -> None:
    request = ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root=str(tmp_path / "outside"),
        max_cases=1000,
        per_case_timeout_ms=250,
        dry_run=True,
    )

    with pytest.raises(ExecutorError, match="artifact_root must be relative"):
        DryRunExecutor().run(request)

    assert not (tmp_path / "outside").exists()


def test_dry_run_executor_rejects_artifact_root_that_escapes_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    request = ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="../outside",
        max_cases=1000,
        per_case_timeout_ms=250,
        dry_run=True,
    )

    with pytest.raises(ExecutorError, match="escapes artifact base"):
        DryRunExecutor().run(request)

    assert not (tmp_path.parent / "outside").exists()


def test_request_from_manifest_payload_rejects_bad_budget() -> None:
    payload: dict[str, object] = {
        "run_id": "ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        "artifact_root": "runs/test",
        "budget": {"max_cases": True, "per_case_timeout_ms": 250},
    }

    with pytest.raises(ExecutorError, match="max_cases"):
        request_from_manifest_payload(payload, dry_run=True)
