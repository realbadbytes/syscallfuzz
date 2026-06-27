from __future__ import annotations

import pytest

from syscallfuzz.domain.models import (
    GeneratorSpec,
    MonitorScope,
    MonitorScopeMode,
    RunBudget,
    RunManifest,
)
from syscallfuzz.monitor.loader import (
    DryRunMonitorLoader,
    MonitorLoadError,
    request_from_manifest,
)
from syscallfuzz.planner.manifest import PlanConfig, create_run_manifest_envelope


def _manifest(scope: MonitorScope) -> RunManifest:
    config = PlanConfig(
        seed=1234,
        kernel_release="6.8.0-lab",
        corpus_revision="linux-6.8-x86_64@sha256:1111",
        artifact_root="runs/test",
        budget=RunBudget(max_cases=1000, per_case_timeout_ms=250),
        scope=scope,
        mutator_sequence=("boundary_integer",),
    )
    envelope = create_run_manifest_envelope(config)
    return RunManifest(
        run_id=envelope.run_id,
        seed=config.seed,
        generator=GeneratorSpec(name="pcg32", version="1"),
        kernel_release=config.kernel_release,
        corpus_revision=config.corpus_revision,
        mutator_sequence=config.mutator_sequence,
        case_stream_id=str(envelope.payload["case_stream_id"]),
        scope=config.scope,
        budget=config.budget,
        artifact_root=config.artifact_root,
    )


def test_dry_run_monitor_loader_does_not_load_for_child_scope() -> None:
    request = request_from_manifest(
        _manifest(MonitorScope(mode=MonitorScopeMode.CHILDREN)),
        dry_run=True,
        allow_broad_scope=False,
    )

    result = DryRunMonitorLoader().load(request)

    assert result.loaded is False
    assert result.dry_run is True
    assert result.scope_mode == "children"


def test_monitor_loader_requires_broad_scope_flag() -> None:
    request = request_from_manifest(
        _manifest(MonitorScope(mode=MonitorScopeMode.CGROUP, cgroup_path="/sys/fs/cgroup/lab")),
        dry_run=True,
        allow_broad_scope=False,
    )

    with pytest.raises(MonitorLoadError, match="allow-broad-scope"):
        DryRunMonitorLoader().load(request)


def test_monitor_loader_refuses_real_load() -> None:
    request = request_from_manifest(
        _manifest(MonitorScope(mode=MonitorScopeMode.CHILDREN)),
        dry_run=False,
        allow_broad_scope=False,
    )

    with pytest.raises(MonitorLoadError, match="out of scope"):
        DryRunMonitorLoader().load(request)
