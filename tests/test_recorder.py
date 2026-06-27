from __future__ import annotations

import json
from pathlib import Path

import pytest

from syscallfuzz.domain.models import (
    ExecutorRunResult,
    GeneratedCase,
    MonitorEvent,
    MonitorEventKind,
    MonitorEventScope,
    OutputEnvelope,
    SyscallArgument,
    SyscallCase,
)
from syscallfuzz.storage import ArtifactRecorder, JsonIoError, artifact_ref
from syscallfuzz.storage.schemas import SchemaLoadError


def _execution_result(root: Path) -> ExecutorRunResult:
    return ExecutorRunResult(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root=str(root),
        dry_run=False,
        planned_cases=1000,
        per_case_timeout_ms=250,
        executed_cases=1,
        timed_out_cases=0,
        summary_path=str(root / "execution_summary.json"),
    )


def _monitor_event_envelope() -> OutputEnvelope:
    event = MonitorEvent(
        event_id="00000000-0000-4000-8000-000000000002",
        pid=4242,
        tid=4242,
        euid=0,
        egid=0,
        cap_effective="0000000000000001",
        scope=MonitorEventScope.CHILD,
        event_kind=MonitorEventKind.PROCESS_EXEC,
    )
    return OutputEnvelope(
        schema="syscallfuzz.monitor_event",
        schema_version="1.0.0",
        producer="syscallfuzz.monitor",
        run_id="00000000-0000-4000-8000-000000000001",
        timestamp_unix_ns=1710000000000000000,
        payload=dict(event.as_dict()),
    )


def _generated_case() -> GeneratedCase:
    case = SyscallCase(
        case_id="openat-empty-path",
        syscall="openat",
        syscall_nr=257,
        args=(SyscallArgument(name="dfd", value_type="int", value="-100"),),
    )
    return GeneratedCase(
        case_index=0,
        stream_case_id="stream-case-0",
        source_case_id=case.case_id,
        case=case,
    )


def test_recorder_appends_execution_summaries_deterministically(tmp_path: Path) -> None:
    recorder = ArtifactRecorder(tmp_path)

    first_ref = recorder.append_execution_summary(_execution_result(tmp_path))
    second_ref = recorder.append_execution_summary(_execution_result(tmp_path))
    records = json.loads((tmp_path / "execution_summaries.json").read_text(encoding="utf-8"))

    assert first_ref.path == "execution_summaries.json"
    assert second_ref.path == "execution_summaries.json"
    assert len(records) == 2
    assert records[0] == records[1]
    assert first_ref.sha256 != second_ref.sha256


def test_recorder_validates_and_reads_monitor_event_envelopes(tmp_path: Path) -> None:
    recorder = ArtifactRecorder(tmp_path)
    envelope = _monitor_event_envelope()

    event_ref = recorder.append_monitor_event(envelope)
    loaded = recorder.read_monitor_events()

    assert event_ref.path == "monitor_events.json"
    assert loaded == (envelope,)


def test_recorder_rejects_invalid_monitor_event(tmp_path: Path) -> None:
    envelope = _monitor_event_envelope()
    envelope.payload["cap_effective"] = "bad"

    with pytest.raises(SchemaLoadError, match="cap_effective"):
        ArtifactRecorder(tmp_path).append_monitor_event(envelope)


def test_recorder_rejects_monitor_event_with_extra_envelope_field(tmp_path: Path) -> None:
    recorder = ArtifactRecorder(tmp_path)
    envelope = _monitor_event_envelope()
    recorder.append_monitor_event(envelope)
    path = tmp_path / "monitor_events.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0]["extra"] = "bad"
    path.write_text(json.dumps(records, sort_keys=True) + "\n", encoding="utf-8")

    with pytest.raises(SchemaLoadError, match="unexpected fields"):
        recorder.read_monitor_events()


def test_artifact_ref_rejects_path_outside_root(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")

    with pytest.raises(JsonIoError, match="escapes"):
        artifact_ref(outside, base=tmp_path)


def test_attempt_append_rejects_symlink_escape_before_write(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside_attempts.json"
    outside.write_text("outside\n", encoding="utf-8")
    attempt_path = tmp_path / "generated_case_attempts.json"
    attempt_path.symlink_to(outside)

    with pytest.raises(JsonIoError, match="could not write"):
        ArtifactRecorder(tmp_path).append_generated_case_attempt(_generated_case())

    assert outside.read_text(encoding="utf-8") == "outside\n"


def test_artifact_ref_wraps_missing_file_error(tmp_path: Path) -> None:
    missing = tmp_path / "missing.txt"

    with pytest.raises(JsonIoError, match="could not read artifact"):
        artifact_ref(missing, base=tmp_path)
