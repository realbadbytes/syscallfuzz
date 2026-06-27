from __future__ import annotations

from typing import Protocol, runtime_checkable

from syscallfuzz.domain.models import ExecutorRunRequest, ExecutorRunResult


@runtime_checkable
class Executor(Protocol):
    def run(self, request: ExecutorRunRequest) -> ExecutorRunResult:
        raise NotImplementedError
