from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from syscallfuzz.domain.models import (
    ArtifactRef,
    ExecutorRunResult,
    GeneratedCase,
    GeneratedInvocationResult,
    OutputEnvelope,
)
from syscallfuzz.storage.jsonio import JsonIoError, append_json_array_object, read_json_array
from syscallfuzz.storage.schemas import (
    SchemaLoadError,
    validate_finding_envelope,
    validate_monitor_event_envelope,
)


@dataclass(frozen=True)
class ArtifactRecorder:
    artifact_root: Path

    def append_execution_summary(self, result: ExecutorRunResult) -> ArtifactRef:
        path = self.artifact_root / "execution_summaries.json"
        append_json_array_object(path, cast("dict[str, object]", result.as_dict()))
        return artifact_ref(path, base=self.artifact_root)

    def append_generated_invocation_result(self, result: GeneratedInvocationResult) -> ArtifactRef:
        _validate_generated_invocation_result(result)
        path = self.artifact_root / "generated_invocation_results.json"
        append_json_array_object(path, result.as_dict())
        return artifact_ref(path, base=self.artifact_root)

    def append_generated_case_attempt(self, case: GeneratedCase) -> ArtifactRef:
        path = self.artifact_root / "generated_case_attempts.json"
        append_json_array_object(path, case.as_dict())
        return artifact_ref(path, base=self.artifact_root)

    def read_generated_invocation_results(self) -> tuple[dict[str, object], ...]:
        path = self.artifact_root / "generated_invocation_results.json"
        raw_records = read_json_array(path)
        for record in raw_records:
            _validate_generated_invocation_record(record)
        return raw_records

    def append_monitor_event(self, envelope: OutputEnvelope) -> ArtifactRef:
        validate_monitor_event_envelope(envelope)
        path = self.artifact_root / "monitor_events.json"
        append_json_array_object(path, envelope.as_dict())
        return artifact_ref(path, base=self.artifact_root)

    def read_monitor_events(self) -> tuple[OutputEnvelope, ...]:
        path = self.artifact_root / "monitor_events.json"
        raw_records = read_json_array(path)
        envelopes: list[OutputEnvelope] = []
        for record in raw_records:
            envelope = _envelope_from_dict(record)
            validate_monitor_event_envelope(envelope)
            if envelope.as_dict() != record:
                raise SchemaLoadError("monitor event envelope has unexpected fields")
            envelopes.append(envelope)
        return tuple(envelopes)

    def append_finding(self, envelope: OutputEnvelope) -> ArtifactRef:
        validate_finding_envelope(envelope)
        path = self.artifact_root / "findings.json"
        append_json_array_object(path, envelope.as_dict())
        return artifact_ref(path, base=self.artifact_root)

    def read_findings(self) -> tuple[OutputEnvelope, ...]:
        path = self.artifact_root / "findings.json"
        raw_records = read_json_array(path)
        envelopes: list[OutputEnvelope] = []
        for record in raw_records:
            envelope = _envelope_from_dict(record)
            validate_finding_envelope(envelope)
            if envelope.as_dict() != record:
                raise SchemaLoadError("finding envelope has unexpected fields")
            envelopes.append(envelope)
        return tuple(envelopes)


def artifact_ref(path: Path, *, base: Path) -> ArtifactRef:
    resolved_base = base.resolve()
    resolved_path = path.resolve()
    if not resolved_path.is_relative_to(resolved_base):
        raise JsonIoError("artifact path escapes artifact root")
    try:
        digest = hashlib.sha256(resolved_path.read_bytes()).hexdigest()
    except OSError as exc:
        raise JsonIoError(f"could not read artifact {resolved_path}") from exc
    return ArtifactRef(path=str(resolved_path.relative_to(resolved_base)), sha256=digest)


def _validate_generated_invocation_result(result: GeneratedInvocationResult) -> None:
    if result.result.case_id != result.generated_case.stream_case_id:
        raise SchemaLoadError("generated invocation result case_id must match stream_case_id")
    if result.result.syscall != result.generated_case.case.syscall:
        raise SchemaLoadError("generated invocation result syscall must match generated case")
    if result.result.syscall_nr != result.generated_case.case.syscall_nr:
        raise SchemaLoadError("generated invocation result syscall_nr must match generated case")


def _validate_generated_invocation_record(record: dict[str, object]) -> None:
    generated_case = record.get("generated_case")
    result = record.get("result")
    if not isinstance(generated_case, dict):
        raise SchemaLoadError("generated invocation record missing generated_case")
    if not isinstance(result, dict):
        raise SchemaLoadError("generated invocation record missing result")
    generated_payload = cast("dict[str, object]", generated_case)
    result_payload = cast("dict[str, object]", result)
    case_payload = _required_object(generated_payload, "case")
    _required_int(generated_payload, "case_index")
    _required_str(generated_payload, "source_case_id")
    stream_case_id = generated_payload.get("stream_case_id")
    result_case_id = result_payload.get("case_id")
    if not isinstance(stream_case_id, str) or not stream_case_id:
        raise SchemaLoadError("generated invocation record missing stream_case_id")
    if result_case_id != stream_case_id:
        raise SchemaLoadError("generated invocation record case_id must match stream_case_id")
    generated_syscall = _required_str(case_payload, "syscall")
    generated_syscall_nr = _required_int(case_payload, "syscall_nr")
    result_syscall = _required_str(result_payload, "syscall")
    result_syscall_nr = _required_int(result_payload, "syscall_nr")
    _required_str(result_payload, "status")
    if result_syscall != generated_syscall:
        raise SchemaLoadError("generated invocation record syscall must match generated case")
    if result_syscall_nr != generated_syscall_nr:
        raise SchemaLoadError("generated invocation record syscall_nr must match generated case")


def _required_object(payload: dict[str, object], key: str) -> dict[str, object]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise SchemaLoadError(f"generated invocation record missing {key}")
    return cast("dict[str, object]", value)


def _envelope_from_dict(payload: dict[str, object]) -> OutputEnvelope:
    schema = _required_str(payload, "schema")
    schema_version = _required_str(payload, "schema_version")
    producer = _required_str(payload, "producer")
    run_id = _required_str(payload, "run_id")
    timestamp_unix_ns = _required_int(payload, "timestamp_unix_ns")
    inner_payload = payload.get("payload")
    if not isinstance(inner_payload, dict):
        raise SchemaLoadError("envelope payload must be an object")
    return OutputEnvelope(
        schema=schema,
        schema_version=schema_version,
        producer=producer,
        run_id=run_id,
        timestamp_unix_ns=timestamp_unix_ns,
        payload=cast("dict[str, object]", inner_payload),
    )


def _required_str(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise SchemaLoadError(f"envelope {key} must be a non-empty string")
    return value


def _required_int(payload: dict[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise SchemaLoadError(f"envelope {key} must be an integer")
    return value
