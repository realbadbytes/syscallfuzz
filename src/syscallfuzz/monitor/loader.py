from __future__ import annotations

from dataclasses import dataclass

from syscallfuzz.domain.models import (
    MonitorLoadRequest,
    MonitorLoadResult,
    MonitorScope,
    MonitorScopeMode,
    RunManifest,
)


class MonitorLoadError(RuntimeError):
    pass


@dataclass(frozen=True)
class DryRunMonitorLoader:
    def load(self, request: MonitorLoadRequest) -> MonitorLoadResult:
        _validate_scope(request.scope, allow_broad_scope=request.allow_broad_scope)
        if not request.dry_run:
            raise MonitorLoadError("real eBPF monitor loading is out of scope for Phase 4")
        return MonitorLoadResult(
            run_id=request.run_id,
            dry_run=True,
            loaded=False,
            scope_mode=request.scope.mode.value,
        )

    def unload(self, run_id: str, *, dry_run: bool) -> MonitorLoadResult:
        if not dry_run:
            raise MonitorLoadError("real eBPF monitor unloading is out of scope for Phase 4")
        return MonitorLoadResult(
            run_id=run_id,
            dry_run=True,
            loaded=False,
            scope_mode=MonitorScopeMode.CHILDREN.value,
        )


def request_from_manifest(
    manifest: RunManifest, *, dry_run: bool, allow_broad_scope: bool
) -> MonitorLoadRequest:
    return MonitorLoadRequest(
        run_id=manifest.run_id,
        scope=manifest.scope,
        dry_run=dry_run,
        allow_broad_scope=allow_broad_scope,
    )


def _validate_scope(scope: MonitorScope, *, allow_broad_scope: bool) -> None:
    if scope.mode == MonitorScopeMode.CHILDREN:
        return
    if not allow_broad_scope:
        raise MonitorLoadError("broad monitor scope requires --allow-broad-scope")
    if scope.mode == MonitorScopeMode.CGROUP and not scope.cgroup_path:
        raise MonitorLoadError("cgroup monitor scope requires cgroup_path")
    if scope.mode == MonitorScopeMode.PID_ALLOWLIST and not scope.pid_allowlist:
        raise MonitorLoadError("pid_allowlist monitor scope requires pid_allowlist")
