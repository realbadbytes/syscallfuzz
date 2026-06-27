from __future__ import annotations

import uuid

from syscallfuzz.domain.models import (
    ArtifactRef,
    Finding,
    FindingKind,
    FindingSeverity,
    SafetyDecision,
    SafetyStopReason,
)


class FindingBuildError(RuntimeError):
    pass


def finding_from_safety_stop(
    *, run_id: str, decision: SafetyDecision, artifact_refs: tuple[ArtifactRef, ...] = ()
) -> Finding | None:
    if not decision.should_stop:
        return None
    if decision.reason is None:
        raise FindingBuildError("safety stop requires a reason")

    kind = _finding_kind(decision.reason)
    severity = _finding_severity(decision.reason)
    summary = decision.detail or f"safety stop: {decision.reason.value}"
    finding_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{run_id}:{decision.reason.value}:{summary}"))
    return Finding(
        finding_id=finding_id,
        run_id=run_id,
        severity=severity,
        kind=kind,
        summary=summary,
        artifact_refs=artifact_refs,
    )


def _finding_kind(reason: SafetyStopReason) -> FindingKind:
    if reason == SafetyStopReason.TIMEOUT:
        return FindingKind.TIMEOUT
    if reason == SafetyStopReason.SYSCALL_FAILURE:
        return FindingKind.CRASH
    if reason == SafetyStopReason.SCOPE_VIOLATION:
        return FindingKind.SCOPE_ESCAPE
    return FindingKind.MONITOR_ERROR


def _finding_severity(reason: SafetyStopReason) -> FindingSeverity:
    if reason == SafetyStopReason.TIMEOUT:
        return FindingSeverity.MEDIUM
    if reason == SafetyStopReason.SYSCALL_FAILURE:
        return FindingSeverity.MEDIUM
    return FindingSeverity.HIGH
