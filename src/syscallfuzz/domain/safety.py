from __future__ import annotations

from collections.abc import Sequence

from syscallfuzz.domain.models import (
    ExecutorRunResult,
    MonitorEvent,
    MonitorEventKind,
    SafetyDecision,
    SafetyDecisionKind,
    SafetyStopReason,
)


def decide_safety(
    *, executor_result: ExecutorRunResult, monitor_events: Sequence[MonitorEvent]
) -> SafetyDecision:
    for event in monitor_events:
        if event.event_kind == MonitorEventKind.MONITOR_ERROR:
            return SafetyDecision(
                kind=SafetyDecisionKind.STOP,
                reason=SafetyStopReason.MONITOR_ERROR,
                detail=f"monitor error event {event.event_id}",
            )
        if event.event_kind == MonitorEventKind.SCOPE_VIOLATION:
            return SafetyDecision(
                kind=SafetyDecisionKind.STOP,
                reason=SafetyStopReason.SCOPE_VIOLATION,
                detail=f"scope violation event {event.event_id}",
            )

    if executor_result.timed_out_cases > 0:
        return SafetyDecision(
            kind=SafetyDecisionKind.STOP,
            reason=SafetyStopReason.TIMEOUT,
            detail=f"{executor_result.timed_out_cases} timed out case(s)",
        )
    if executor_result.failed_cases > 0:
        return SafetyDecision(
            kind=SafetyDecisionKind.STOP,
            reason=SafetyStopReason.SYSCALL_FAILURE,
            detail=f"{executor_result.failed_cases} failed syscall case(s)",
        )

    return SafetyDecision(kind=SafetyDecisionKind.CONTINUE)
