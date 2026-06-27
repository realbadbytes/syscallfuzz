from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from syscallfuzz.domain.models import ExecutorRunRequest, ExecutorRunResult


class ExecutorError(RuntimeError):
    pass


@dataclass(frozen=True)
class DryRunExecutor:
    artifact_base: Path | None = None

    def run(self, request: ExecutorRunRequest) -> ExecutorRunResult:
        if not request.dry_run:
            raise ExecutorError("real syscall execution is out of scope for Phase 3")

        artifact_root = self._artifact_root(request)
        artifact_root.mkdir(parents=True, exist_ok=True)
        summary_path = artifact_root / "execution_summary.json"
        result = ExecutorRunResult(
            run_id=request.run_id,
            artifact_root=str(artifact_root),
            dry_run=True,
            planned_cases=request.max_cases,
            per_case_timeout_ms=request.per_case_timeout_ms,
            executed_cases=0,
            timed_out_cases=0,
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


def request_from_manifest_payload(
    payload: dict[str, object], *, dry_run: bool
) -> ExecutorRunRequest:
    budget = payload.get("budget")
    if not isinstance(budget, dict):
        raise ExecutorError("manifest payload missing budget object")
    budget_payload = cast("dict[str, object]", budget)

    max_cases = budget_payload.get("max_cases")
    per_case_timeout_ms = budget_payload.get("per_case_timeout_ms")
    run_id = payload.get("run_id")
    artifact_root = payload.get("artifact_root")

    if not isinstance(run_id, str) or not run_id:
        raise ExecutorError("manifest payload missing run_id")
    if not isinstance(artifact_root, str) or not artifact_root:
        raise ExecutorError("manifest payload missing artifact_root")
    if isinstance(max_cases, bool) or not isinstance(max_cases, int) or max_cases < 1:
        raise ExecutorError("manifest payload has invalid budget.max_cases")
    if (
        isinstance(per_case_timeout_ms, bool)
        or not isinstance(per_case_timeout_ms, int)
        or per_case_timeout_ms < 1
    ):
        raise ExecutorError("manifest payload has invalid budget.per_case_timeout_ms")

    return ExecutorRunRequest(
        run_id=run_id,
        artifact_root=artifact_root,
        max_cases=max_cases,
        per_case_timeout_ms=per_case_timeout_ms,
        dry_run=dry_run,
    )
