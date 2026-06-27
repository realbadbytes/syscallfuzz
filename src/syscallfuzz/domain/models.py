from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class DoctorCheck:
    name: str
    supported: bool
    detail: str

    def as_dict(self) -> dict[str, bool | str]:
        return {
            "name": self.name,
            "supported": self.supported,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class DoctorReport:
    checks: tuple[DoctorCheck, ...]

    @property
    def is_supported(self) -> bool:
        return all(check.supported for check in self.checks)

    def summary(self) -> str:
        if self.is_supported:
            return "SyscallFuzz doctor: supported"
        return "SyscallFuzz doctor: unsupported"

    def as_dict(self) -> dict[str, bool | list[dict[str, bool | str]]]:
        return {
            "supported": self.is_supported,
            "checks": [check.as_dict() for check in self.checks],
        }


class MonitorScopeMode(Enum):
    CHILDREN = "children"
    CGROUP = "cgroup"
    PID_ALLOWLIST = "pid_allowlist"


class MonitorEventScope(Enum):
    CHILD = "child"
    CGROUP = "cgroup"
    PID_ALLOWLIST = "pid_allowlist"


class MonitorEventKind(Enum):
    PROCESS_EXEC = "process_exec"
    PROCESS_EXIT = "process_exit"
    SYSCALL_ENTER = "syscall_enter"
    SYSCALL_EXIT = "syscall_exit"
    SCOPE_VIOLATION = "scope_violation"
    MONITOR_ERROR = "monitor_error"


class SafetyDecisionKind(Enum):
    CONTINUE = "continue"
    STOP = "stop"


class SafetyStopReason(Enum):
    MONITOR_ERROR = "monitor_error"
    SCOPE_VIOLATION = "scope_violation"
    TIMEOUT = "timeout"
    SYSCALL_FAILURE = "syscall_failure"


class FindingSeverity(Enum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class FindingKind(Enum):
    CRASH = "crash"
    TIMEOUT = "timeout"
    SCOPE_ESCAPE = "scope_escape"
    PRIVILEGED_ACTIVITY = "privileged_activity"
    MONITOR_ERROR = "monitor_error"


class SyscallAbi(Enum):
    LINUX_X86_64 = "linux-x86_64"


class NativeSyscallStatus(Enum):
    DRY_RUN = "dry_run"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


@dataclass(frozen=True)
class GeneratorSpec:
    name: str
    version: str

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "version": self.version}


@dataclass(frozen=True)
class MonitorScope:
    mode: MonitorScopeMode
    cgroup_path: str | None = None
    pid_allowlist: tuple[int, ...] = ()

    def as_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {"mode": self.mode.value}
        if self.cgroup_path is not None:
            payload["cgroup_path"] = self.cgroup_path
        if self.pid_allowlist:
            payload["pid_allowlist"] = list(self.pid_allowlist)
        return payload


@dataclass(frozen=True)
class RunBudget:
    max_cases: int
    per_case_timeout_ms: int

    def as_dict(self) -> dict[str, int]:
        return {
            "max_cases": self.max_cases,
            "per_case_timeout_ms": self.per_case_timeout_ms,
        }


@dataclass(frozen=True)
class RunManifest:
    run_id: str
    seed: int
    generator: GeneratorSpec
    kernel_release: str
    corpus_revision: str
    mutator_sequence: tuple[str, ...]
    case_stream_id: str
    scope: MonitorScope
    budget: RunBudget
    artifact_root: str
    schema_version: str = "1.0.0"

    def as_dict(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "schema_version": self.schema_version,
            "seed": self.seed,
            "generator": self.generator.as_dict(),
            "kernel_release": self.kernel_release,
            "corpus_revision": self.corpus_revision,
            "mutator_sequence": list(self.mutator_sequence),
            "case_stream_id": self.case_stream_id,
            "scope": self.scope.as_dict(),
            "budget": self.budget.as_dict(),
            "artifact_root": self.artifact_root,
        }


@dataclass(frozen=True)
class SyscallArgument:
    name: str
    value_type: str
    value: str

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "type": self.value_type, "value": self.value}


@dataclass(frozen=True)
class SyscallCase:
    case_id: str
    syscall: str
    syscall_nr: int
    args: tuple[SyscallArgument, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "syscall": self.syscall,
            "syscall_nr": self.syscall_nr,
            "args": [argument.as_dict() for argument in self.args],
        }


@dataclass(frozen=True)
class SyscallCorpus:
    schema_version: str
    corpus_revision: str
    abi: SyscallAbi
    cases: tuple[SyscallCase, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "corpus_revision": self.corpus_revision,
            "abi": self.abi.value,
            "syscalls": [case.as_dict() for case in self.cases],
        }


@dataclass(frozen=True)
class NativeSyscallRequest:
    case_id: str
    abi: SyscallAbi
    syscall: str
    syscall_nr: int
    args: tuple[SyscallArgument, ...]
    timeout_ms: int
    lab_mode: bool

    def as_dict(self) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "abi": self.abi.value,
            "syscall": self.syscall,
            "syscall_nr": self.syscall_nr,
            "args": [argument.as_dict() for argument in self.args],
            "timeout_ms": self.timeout_ms,
            "lab_mode": self.lab_mode,
        }


@dataclass(frozen=True)
class NativeSyscallResult:
    case_id: str
    syscall: str
    syscall_nr: int
    status: NativeSyscallStatus
    return_value: int | None = None
    errno: int | None = None
    detail: str = ""

    def as_dict(self) -> dict[str, int | str]:
        payload: dict[str, int | str] = {
            "case_id": self.case_id,
            "syscall": self.syscall,
            "syscall_nr": self.syscall_nr,
            "status": self.status.value,
            "detail": self.detail,
        }
        if self.return_value is not None:
            payload["return_value"] = self.return_value
        if self.errno is not None:
            payload["errno"] = self.errno
        return payload


@dataclass(frozen=True)
class GeneratedCase:
    case_index: int
    stream_case_id: str
    source_case_id: str
    case: SyscallCase

    def as_dict(self) -> dict[str, object]:
        return {
            "case_index": self.case_index,
            "stream_case_id": self.stream_case_id,
            "source_case_id": self.source_case_id,
            "case": self.case.as_dict(),
        }


@dataclass(frozen=True)
class GeneratedInvocationResult:
    generated_case: GeneratedCase
    result: NativeSyscallResult

    def as_dict(self) -> dict[str, object]:
        return {
            "generated_case": self.generated_case.as_dict(),
            "result": self.result.as_dict(),
        }


@dataclass(frozen=True)
class OutputEnvelope:
    schema: str
    schema_version: str
    producer: str
    run_id: str
    timestamp_unix_ns: int
    payload: dict[str, object]

    def as_dict(self) -> dict[str, object]:
        return {
            "schema": self.schema,
            "schema_version": self.schema_version,
            "producer": self.producer,
            "run_id": self.run_id,
            "timestamp_unix_ns": self.timestamp_unix_ns,
            "payload": self.payload,
        }


@dataclass(frozen=True)
class ArtifactRef:
    path: str
    sha256: str

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "sha256": self.sha256}


@dataclass(frozen=True)
class MonitorEvent:
    event_id: str
    pid: int
    tid: int
    euid: int
    egid: int
    cap_effective: str
    scope: MonitorEventScope
    event_kind: MonitorEventKind
    syscall: str | None = None
    syscall_nr: int | None = None

    def as_dict(self) -> dict[str, int | str]:
        payload: dict[str, int | str] = {
            "event_id": self.event_id,
            "pid": self.pid,
            "tid": self.tid,
            "euid": self.euid,
            "egid": self.egid,
            "cap_effective": self.cap_effective,
            "scope": self.scope.value,
            "event_kind": self.event_kind.value,
        }
        if self.syscall is not None:
            payload["syscall"] = self.syscall
        if self.syscall_nr is not None:
            payload["syscall_nr"] = self.syscall_nr
        return payload


@dataclass(frozen=True)
class ExecutorRunRequest:
    run_id: str
    artifact_root: str
    max_cases: int
    per_case_timeout_ms: int
    dry_run: bool


@dataclass(frozen=True)
class ExecutorRunResult:
    run_id: str
    artifact_root: str
    dry_run: bool
    planned_cases: int
    per_case_timeout_ms: int
    executed_cases: int
    timed_out_cases: int
    summary_path: str
    failed_cases: int = 0

    def as_dict(self) -> dict[str, bool | int | str]:
        return {
            "run_id": self.run_id,
            "artifact_root": self.artifact_root,
            "dry_run": self.dry_run,
            "planned_cases": self.planned_cases,
            "per_case_timeout_ms": self.per_case_timeout_ms,
            "executed_cases": self.executed_cases,
            "timed_out_cases": self.timed_out_cases,
            "summary_path": self.summary_path,
            "failed_cases": self.failed_cases,
        }


@dataclass(frozen=True)
class MonitorLoadRequest:
    run_id: str
    scope: MonitorScope
    dry_run: bool
    allow_broad_scope: bool


@dataclass(frozen=True)
class MonitorLoadResult:
    run_id: str
    dry_run: bool
    loaded: bool
    scope_mode: str

    def as_dict(self) -> dict[str, bool | str]:
        return {
            "run_id": self.run_id,
            "dry_run": self.dry_run,
            "loaded": self.loaded,
            "scope_mode": self.scope_mode,
        }


@dataclass(frozen=True)
class SafetyDecision:
    kind: SafetyDecisionKind
    reason: SafetyStopReason | None = None
    detail: str = ""

    @property
    def should_stop(self) -> bool:
        return self.kind == SafetyDecisionKind.STOP

    def as_dict(self) -> dict[str, bool | str]:
        payload: dict[str, bool | str] = {
            "kind": self.kind.value,
            "should_stop": self.should_stop,
            "detail": self.detail,
        }
        if self.reason is not None:
            payload["reason"] = self.reason.value
        return payload


@dataclass(frozen=True)
class Finding:
    finding_id: str
    run_id: str
    severity: FindingSeverity
    kind: FindingKind
    summary: str
    artifact_refs: tuple[ArtifactRef, ...] = ()
    case_id: str | None = None

    def as_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "finding_id": self.finding_id,
            "run_id": self.run_id,
            "severity": self.severity.value,
            "kind": self.kind.value,
            "summary": self.summary,
        }
        if self.case_id is not None:
            payload["case_id"] = self.case_id
        if self.artifact_refs:
            payload["artifact_refs"] = [
                artifact_ref.as_dict() for artifact_ref in self.artifact_refs
            ]
        return payload
