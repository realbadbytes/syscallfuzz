from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from syscallfuzz.domain.executor import Executor
from syscallfuzz.domain.findings import finding_from_safety_stop
from syscallfuzz.domain.models import (
    ArtifactRef,
    ExecutorRunRequest,
    ExecutorRunResult,
    OutputEnvelope,
)
from syscallfuzz.domain.safety import decide_safety
from syscallfuzz.storage import ArtifactRecorder

FINDING_SCHEMA = "syscallfuzz.finding"
PRODUCER = "syscallfuzz.safety"
SCHEMA_VERSION = "1.0.0"


class OrchestrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class SingleRunResult:
    run_id: str
    should_stop: bool
    execution_ref: ArtifactRef
    finding_ref: ArtifactRef | None = None


@dataclass(frozen=True)
class SingleRunOrchestrator:
    executor: Executor
    timestamp_unix_ns: int = 0

    def run(self, request: ExecutorRunRequest) -> SingleRunResult:
        executor_result = self.executor.run(request)
        _validate_executor_result_identity(request=request, result=executor_result)
        recorder = ArtifactRecorder(Path(executor_result.artifact_root))
        execution_ref = recorder.append_execution_summary(executor_result)
        decision = decide_safety(executor_result=executor_result, monitor_events=())
        finding = finding_from_safety_stop(
            run_id=executor_result.run_id,
            decision=decision,
            artifact_refs=(execution_ref,),
        )
        finding_ref: ArtifactRef | None = None
        if finding is not None:
            finding_ref = recorder.append_finding(
                OutputEnvelope(
                    schema=FINDING_SCHEMA,
                    schema_version=SCHEMA_VERSION,
                    producer=PRODUCER,
                    run_id=executor_result.run_id,
                    timestamp_unix_ns=self.timestamp_unix_ns,
                    payload=finding.as_dict(),
                )
            )
        return SingleRunResult(
            run_id=executor_result.run_id,
            should_stop=decision.should_stop,
            execution_ref=execution_ref,
            finding_ref=finding_ref,
        )


def _validate_executor_result_identity(
    *, request: ExecutorRunRequest, result: ExecutorRunResult
) -> None:
    if result.run_id != request.run_id:
        raise OrchestrationError("executor result run_id does not match request")
    if not _artifact_root_matches(request.artifact_root, result.artifact_root):
        raise OrchestrationError("executor result artifact_root does not match request")


def _artifact_root_matches(request_root: str, result_root: str) -> bool:
    request_path = Path(request_root)
    result_path = Path(result_root)
    if request_path.is_absolute():
        return result_path.resolve() == request_path.resolve()
    if ".." in request_path.parts:
        return False
    request_parts = request_path.parts
    if not request_parts or len(result_path.parts) < len(request_parts):
        return False
    return result_path.parts[-len(request_parts) :] == request_parts
