from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest

from syscallfuzz.domain.models import (
    GeneratedCase,
    GeneratedInvocationResult,
    NativeSyscallResult,
    NativeSyscallStatus,
    SafetyStopReason,
    SyscallArgument,
    SyscallCase,
)
from syscallfuzz.domain.safety import decide_safety
from syscallfuzz.invocation import InvocationError, summarize_invocation_results
from syscallfuzz.storage import ArtifactRecorder
from syscallfuzz.storage.schemas import SchemaLoadError


def _generated_result(
    *,
    stream_case_id: str = "stream-case-0",
    status: NativeSyscallStatus = NativeSyscallStatus.COMPLETED,
) -> GeneratedInvocationResult:
    source_case = SyscallCase(
        case_id="openat-empty-path",
        syscall="openat",
        syscall_nr=257,
        args=(SyscallArgument(name="dfd", value_type="int", value="-100"),),
    )
    generated_case = GeneratedCase(
        case_index=0,
        stream_case_id=stream_case_id,
        source_case_id=source_case.case_id,
        case=source_case,
    )
    return GeneratedInvocationResult(
        generated_case=generated_case,
        result=NativeSyscallResult(
            case_id=stream_case_id,
            syscall=source_case.syscall,
            syscall_nr=source_case.syscall_nr,
            status=status,
            return_value=0 if status is NativeSyscallStatus.COMPLETED else None,
        ),
    )


def test_recorder_appends_generated_invocation_results(tmp_path: Path) -> None:
    recorder = ArtifactRecorder(tmp_path)

    result_ref = recorder.append_generated_invocation_result(_generated_result())
    records = recorder.read_generated_invocation_results()

    assert result_ref.path == "generated_invocation_results.json"
    assert len(records) == 1
    generated_case = cast("dict[str, object]", records[0]["generated_case"])
    result = cast("dict[str, object]", records[0]["result"])
    assert generated_case["stream_case_id"] == "stream-case-0"
    assert result["status"] == "completed"


def test_recorder_rejects_generated_invocation_case_id_mismatch(tmp_path: Path) -> None:
    generated_result = _generated_result()
    mismatched = GeneratedInvocationResult(
        generated_case=generated_result.generated_case,
        result=NativeSyscallResult(
            case_id="different-case",
            syscall="openat",
            syscall_nr=257,
            status=NativeSyscallStatus.COMPLETED,
        ),
    )

    with pytest.raises(SchemaLoadError, match="stream_case_id"):
        ArtifactRecorder(tmp_path).append_generated_invocation_result(mismatched)


def test_recorder_rejects_generated_invocation_syscall_mismatch(tmp_path: Path) -> None:
    generated_result = _generated_result()
    mismatched = GeneratedInvocationResult(
        generated_case=generated_result.generated_case,
        result=NativeSyscallResult(
            case_id=generated_result.generated_case.stream_case_id,
            syscall="close",
            syscall_nr=generated_result.generated_case.case.syscall_nr,
            status=NativeSyscallStatus.COMPLETED,
        ),
    )

    with pytest.raises(SchemaLoadError, match="syscall"):
        ArtifactRecorder(tmp_path).append_generated_invocation_result(mismatched)


def test_recorder_rejects_corrupt_generated_invocation_record(tmp_path: Path) -> None:
    recorder = ArtifactRecorder(tmp_path)
    recorder.append_generated_invocation_result(_generated_result())
    path = tmp_path / "generated_invocation_results.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0]["result"]["case_id"] = "different-case"
    path.write_text(json.dumps(records, sort_keys=True) + "\n", encoding="utf-8")

    with pytest.raises(SchemaLoadError, match="stream_case_id"):
        recorder.read_generated_invocation_results()


def test_recorder_rejects_generated_invocation_record_missing_replay_fields(
    tmp_path: Path,
) -> None:
    recorder = ArtifactRecorder(tmp_path)
    recorder.append_generated_invocation_result(_generated_result())
    path = tmp_path / "generated_invocation_results.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    del records[0]["generated_case"]["case"]
    path.write_text(json.dumps(records, sort_keys=True) + "\n", encoding="utf-8")

    with pytest.raises(SchemaLoadError, match="case"):
        recorder.read_generated_invocation_results()


def test_recorder_rejects_generated_invocation_record_syscall_mismatch(
    tmp_path: Path,
) -> None:
    recorder = ArtifactRecorder(tmp_path)
    recorder.append_generated_invocation_result(_generated_result())
    path = tmp_path / "generated_invocation_results.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0]["result"]["syscall_nr"] = 3
    path.write_text(json.dumps(records, sort_keys=True) + "\n", encoding="utf-8")

    with pytest.raises(SchemaLoadError, match="syscall_nr"):
        recorder.read_generated_invocation_results()


def test_invocation_summary_feeds_existing_safety_timeout_path(tmp_path: Path) -> None:
    summary = summarize_invocation_results(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root=str(tmp_path),
        results=(_generated_result(status=NativeSyscallStatus.TIMED_OUT),),
        per_case_timeout_ms=250,
        summary_path=str(tmp_path / "generated_invocation_summary.json"),
    )

    decision = decide_safety(executor_result=summary, monitor_events=())

    assert summary.executed_cases == 1
    assert summary.timed_out_cases == 1
    assert decision.should_stop is True
    assert decision.reason is SafetyStopReason.TIMEOUT


def test_invocation_summary_rejects_invalid_timeout(tmp_path: Path) -> None:
    with pytest.raises(InvocationError, match="per_case_timeout_ms"):
        summarize_invocation_results(
            run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
            artifact_root=str(tmp_path),
            results=(_generated_result(),),
            per_case_timeout_ms=0,
            summary_path=str(tmp_path / "generated_invocation_summary.json"),
        )
