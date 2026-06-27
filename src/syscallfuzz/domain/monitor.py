from __future__ import annotations

from typing import Protocol, runtime_checkable

from syscallfuzz.domain.models import MonitorLoadRequest, MonitorLoadResult


@runtime_checkable
class MonitorLoader(Protocol):
    def load(self, request: MonitorLoadRequest) -> MonitorLoadResult:
        raise NotImplementedError

    def unload(self, run_id: str, *, dry_run: bool) -> MonitorLoadResult:
        raise NotImplementedError
