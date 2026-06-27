from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from syscallfuzz.domain.models import ExecutorRunRequest, ExecutorRunResult
from syscallfuzz.executor.dry_run import ExecutorError


@dataclass(frozen=True)
class SupervisedExecutor:
    artifact_base: Path | None = None
    case_command: tuple[str, ...] = (sys.executable, "-c", "")

    def run(self, request: ExecutorRunRequest) -> ExecutorRunResult:
        if request.dry_run:
            raise ExecutorError("supervised execution requires dry_run=false")

        artifact_root = self._artifact_root(request)
        artifact_root.mkdir(parents=True, exist_ok=True)
        summary_path = artifact_root / "execution_summary.json"
        timed_out_cases = _run_case_probe(
            self.case_command, timeout_seconds=request.per_case_timeout_ms / 1000
        )
        result = ExecutorRunResult(
            run_id=request.run_id,
            artifact_root=str(artifact_root),
            dry_run=False,
            planned_cases=request.max_cases,
            per_case_timeout_ms=request.per_case_timeout_ms,
            executed_cases=1,
            timed_out_cases=timed_out_cases,
            summary_path=str(summary_path),
        )
        summary_path.write_text(
            json.dumps(result.as_dict(), sort_keys=True) + "\n", encoding="utf-8"
        )
        return result

    def _artifact_root(self, request: ExecutorRunRequest) -> Path:
        configured_root = Path(request.artifact_root)
        if configured_root.is_absolute():
            raise ExecutorError("artifact_root must be relative")
        artifact_base = (self.artifact_base or Path.cwd()).resolve()
        artifact_root = (artifact_base / configured_root).resolve()
        if not artifact_root.is_relative_to(artifact_base):
            raise ExecutorError("artifact_root escapes artifact base")
        return artifact_root


def _run_case_probe(command: Sequence[str], *, timeout_seconds: float) -> int:
    try:
        subprocess.run(
            list(command),
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return 1
    return 0
