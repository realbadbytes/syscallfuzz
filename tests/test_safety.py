from __future__ import annotations

from syscallfuzz.domain.models import (
    ExecutorRunResult,
    MonitorEvent,
    MonitorEventKind,
    MonitorEventScope,
    SafetyDecisionKind,
    SafetyStopReason,
)
from syscallfuzz.domain.safety import decide_safety


def _executor_result(*, timed_out_cases: int = 0, failed_cases: int = 0) -> ExecutorRunResult:
    return ExecutorRunResult(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="runs/test",
        dry_run=False,
        planned_cases=1000,
        per_case_timeout_ms=250,
        executed_cases=1,
        timed_out_cases=timed_out_cases,
        summary_path="runs/test/execution_summary.json",
        failed_cases=failed_cases,
    )


def _event(kind: MonitorEventKind) -> MonitorEvent:
    return MonitorEvent(
        event_id="00000000-0000-4000-8000-000000000002",
        pid=4242,
        tid=4242,
        euid=0,
        egid=0,
        cap_effective="0000000000000001",
        scope=MonitorEventScope.CHILD,
        event_kind=kind,
    )


def test_safety_continue_without_stop_signals() -> None:
    decision = decide_safety(
        executor_result=_executor_result(),
        monitor_events=(_event(MonitorEventKind.PROCESS_EXEC),),
    )

    assert decision.kind == SafetyDecisionKind.CONTINUE
    assert decision.should_stop is False
    assert decision.reason is None


def test_safety_stops_on_monitor_error() -> None:
    decision = decide_safety(
        executor_result=_executor_result(),
        monitor_events=(_event(MonitorEventKind.MONITOR_ERROR),),
    )

    assert decision.should_stop is True
    assert decision.reason == SafetyStopReason.MONITOR_ERROR


def test_safety_stops_on_scope_violation() -> None:
    decision = decide_safety(
        executor_result=_executor_result(),
        monitor_events=(_event(MonitorEventKind.SCOPE_VIOLATION),),
    )

    assert decision.should_stop is True
    assert decision.reason == SafetyStopReason.SCOPE_VIOLATION


def test_safety_stops_on_executor_timeout() -> None:
    decision = decide_safety(executor_result=_executor_result(timed_out_cases=1), monitor_events=())

    assert decision.should_stop is True
    assert decision.reason == SafetyStopReason.TIMEOUT


def test_safety_stops_on_failed_syscall_cases() -> None:
    decision = decide_safety(executor_result=_executor_result(failed_cases=1), monitor_events=())

    assert decision.should_stop is True
    assert decision.reason == SafetyStopReason.SYSCALL_FAILURE
    assert decision.detail == "1 failed syscall case(s)"


def test_safety_decision_serializes_deterministically() -> None:
    decision = decide_safety(executor_result=_executor_result(timed_out_cases=2), monitor_events=())

    assert decision.as_dict() == {
        "detail": "2 timed out case(s)",
        "kind": "stop",
        "reason": "timeout",
        "should_stop": True,
    }
