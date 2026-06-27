from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from syscallfuzz.domain.models import ExecutorRunRequest
from syscallfuzz.executor import ExecutorError, SupervisedExecutor


def _request(*, timeout_ms: int = 250) -> ExecutorRunRequest:
    return ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="runs/test",
        max_cases=1000,
        per_case_timeout_ms=timeout_ms,
        dry_run=False,
    )


def test_supervised_executor_runs_fixed_probe_and_writes_summary(tmp_path: Path) -> None:
    result = SupervisedExecutor(artifact_base=tmp_path).run(_request())
    summary = json.loads(Path(result.summary_path).read_text(encoding="utf-8"))

    assert result.executed_cases == 1
    assert summary["dry_run"] is False
    assert summary["executed_cases"] == 1
    assert summary["timed_out_cases"] == 0


def test_supervised_executor_records_probe_timeout(tmp_path: Path) -> None:
    executor = SupervisedExecutor(
        artifact_base=tmp_path,
        case_command=(sys.executable, "-c", "import time; time.sleep(1)"),
    )

    result = executor.run(_request(timeout_ms=1))

    assert result.executed_cases == 1
    assert result.timed_out_cases == 1


def test_supervised_executor_rejects_artifact_escape(tmp_path: Path) -> None:
    request = ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="../outside",
        max_cases=1000,
        per_case_timeout_ms=250,
        dry_run=False,
    )

    with pytest.raises(ExecutorError, match="escapes artifact base"):
        SupervisedExecutor(artifact_base=tmp_path).run(request)
