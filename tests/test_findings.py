from __future__ import annotations

from pathlib import Path

import pytest

from syscallfuzz.domain.findings import FindingBuildError, finding_from_safety_stop
from syscallfuzz.domain.models import (
    ArtifactRef,
    FindingKind,
    FindingSeverity,
    OutputEnvelope,
    SafetyDecision,
    SafetyDecisionKind,
    SafetyStopReason,
)
from syscallfuzz.storage import ArtifactRecorder, validate_finding_envelope
from syscallfuzz.storage.schemas import SchemaLoadError


def _stop(reason: SafetyStopReason, detail: str) -> SafetyDecision:
    return SafetyDecision(kind=SafetyDecisionKind.STOP, reason=reason, detail=detail)


def _envelope(payload: dict[str, object]) -> OutputEnvelope:
    return OutputEnvelope(
        schema="syscallfuzz.finding",
        schema_version="1.0.0",
        producer="syscallfuzz.safety",
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        timestamp_unix_ns=1710000000000000000,
        payload=payload,
    )


def test_finding_builder_returns_none_for_continue() -> None:
    decision = SafetyDecision(kind=SafetyDecisionKind.CONTINUE)

    assert (
        finding_from_safety_stop(run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05", decision=decision)
        is None
    )


def test_finding_builder_rejects_stop_without_reason() -> None:
    decision = SafetyDecision(kind=SafetyDecisionKind.STOP)

    with pytest.raises(FindingBuildError, match="requires a reason"):
        finding_from_safety_stop(run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05", decision=decision)


def test_finding_builder_maps_timeout_stop() -> None:
    finding = finding_from_safety_stop(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        decision=_stop(SafetyStopReason.TIMEOUT, "1 timed out case(s)"),
        artifact_refs=(ArtifactRef(path="execution_summaries.json", sha256="a" * 64),),
    )

    assert finding is not None
    assert finding.kind == FindingKind.TIMEOUT
    assert finding.severity == FindingSeverity.MEDIUM
    assert finding.as_dict()["artifact_refs"] == [
        {"path": "execution_summaries.json", "sha256": "a" * 64}
    ]


def test_finding_builder_maps_syscall_failure_stop() -> None:
    finding = finding_from_safety_stop(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        decision=_stop(SafetyStopReason.SYSCALL_FAILURE, "1 failed syscall case(s)"),
    )

    assert finding is not None
    assert finding.kind == FindingKind.CRASH
    assert finding.severity == FindingSeverity.MEDIUM


def test_finding_builder_is_deterministic() -> None:
    decision = _stop(SafetyStopReason.SCOPE_VIOLATION, "scope violation event e")

    first = finding_from_safety_stop(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05", decision=decision
    )
    second = finding_from_safety_stop(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05", decision=decision
    )

    assert first == second
    assert first is not None
    assert first.kind == FindingKind.SCOPE_ESCAPE
    assert first.severity == FindingSeverity.HIGH


def test_finding_envelope_validates() -> None:
    finding = finding_from_safety_stop(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        decision=_stop(SafetyStopReason.MONITOR_ERROR, "monitor error event e"),
    )
    assert finding is not None

    validate_finding_envelope(_envelope(finding.as_dict()))


def test_finding_envelope_rejects_bad_artifact_hash() -> None:
    finding = finding_from_safety_stop(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        decision=_stop(SafetyStopReason.TIMEOUT, "timeout"),
        artifact_refs=(ArtifactRef(path="execution_summaries.json", sha256="bad"),),
    )
    assert finding is not None

    with pytest.raises(SchemaLoadError, match="sha256"):
        validate_finding_envelope(_envelope(finding.as_dict()))


def test_finding_envelope_rejects_artifact_ref_traversal() -> None:
    finding = finding_from_safety_stop(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        decision=_stop(SafetyStopReason.TIMEOUT, "timeout"),
        artifact_refs=(ArtifactRef(path="../../outside.json", sha256="a" * 64),),
    )
    assert finding is not None

    with pytest.raises(SchemaLoadError, match="artifact_refs"):
        validate_finding_envelope(_envelope(finding.as_dict()))


def test_finding_envelope_rejects_mismatched_run_id() -> None:
    finding = finding_from_safety_stop(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        decision=_stop(SafetyStopReason.TIMEOUT, "timeout"),
    )
    assert finding is not None
    envelope = _envelope(finding.as_dict())
    mismatched = OutputEnvelope(
        schema=envelope.schema,
        schema_version=envelope.schema_version,
        producer=envelope.producer,
        run_id="00000000-0000-4000-8000-000000000001",
        timestamp_unix_ns=envelope.timestamp_unix_ns,
        payload=envelope.payload,
    )

    with pytest.raises(SchemaLoadError, match="run_id"):
        validate_finding_envelope(mismatched)


def test_recorder_persists_finding_envelopes(tmp_path: Path) -> None:
    finding = finding_from_safety_stop(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        decision=_stop(SafetyStopReason.TIMEOUT, "timeout"),
    )
    assert finding is not None
    envelope = _envelope(finding.as_dict())
    recorder = ArtifactRecorder(tmp_path)

    ref = recorder.append_finding(envelope)
    loaded = recorder.read_findings()

    assert ref.path == "findings.json"
    assert loaded == (envelope,)
