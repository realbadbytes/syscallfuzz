from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from syscallfuzz.domain.findings import FindingBuildError, finding_from_safety_stop
from syscallfuzz.domain.invocation import NativeSyscallInvoker
from syscallfuzz.domain.models import (
    ArtifactRef,
    ExecutorRunResult,
    GeneratedCase,
    OutputEnvelope,
    SyscallAbi,
    SyscallCorpus,
)
from syscallfuzz.domain.safety import decide_safety
from syscallfuzz.invocation import (
    DryRunNativeSyscallInvoker,
    InvocationError,
    invoke_generated_cases,
    summarize_invocation_results,
)
from syscallfuzz.storage import ArtifactRecorder, JsonIoError

FINDING_SCHEMA = "syscallfuzz.finding"
PRODUCER = "syscallfuzz.safety"
SCHEMA_VERSION = "1.0.0"


class CampaignError(RuntimeError):
    pass


@dataclass(frozen=True)
class CampaignRunResult:
    summary: ExecutorRunResult
    attempt_ref: ArtifactRef
    summary_ref: ArtifactRef
    result_ref: ArtifactRef
    should_stop: bool = False
    finding_ref: ArtifactRef | None = None

    def as_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "summary": self.summary.as_dict(),
            "attempt_ref": self.attempt_ref.as_dict(),
            "summary_ref": self.summary_ref.as_dict(),
            "result_ref": self.result_ref.as_dict(),
            "should_stop": self.should_stop,
        }
        if self.finding_ref is not None:
            payload["finding_ref"] = self.finding_ref.as_dict()
        return payload


def run_dry_run_campaign(
    *,
    corpus: SyscallCorpus,
    artifact_base: Path,
    artifact_root: str,
    run_id: str,
    seed: int,
    mutator_sequence: tuple[str, ...],
    max_cases: int,
    abi: SyscallAbi,
    timeout_ms: int,
) -> CampaignRunResult:
    return _run_campaign(
        corpus=corpus,
        artifact_base=artifact_base,
        artifact_root=artifact_root,
        run_id=run_id,
        seed=seed,
        mutator_sequence=mutator_sequence,
        max_cases=max_cases,
        abi=abi,
        timeout_ms=timeout_ms,
        helper=DryRunNativeSyscallInvoker(),
        dry_run=True,
    )


def run_lab_campaign(
    *,
    corpus: SyscallCorpus,
    artifact_base: Path,
    artifact_root: str,
    run_id: str,
    seed: int,
    mutator_sequence: tuple[str, ...],
    max_cases: int,
    abi: SyscallAbi,
    timeout_ms: int,
    helper: NativeSyscallInvoker,
) -> CampaignRunResult:
    return _run_campaign(
        corpus=corpus,
        artifact_base=artifact_base,
        artifact_root=artifact_root,
        run_id=run_id,
        seed=seed,
        mutator_sequence=mutator_sequence,
        max_cases=max_cases,
        abi=abi,
        timeout_ms=timeout_ms,
        helper=helper,
        dry_run=False,
    )


def _run_campaign(
    *,
    corpus: SyscallCorpus,
    artifact_base: Path,
    artifact_root: str,
    run_id: str,
    seed: int,
    mutator_sequence: tuple[str, ...],
    max_cases: int,
    abi: SyscallAbi,
    timeout_ms: int,
    helper: NativeSyscallInvoker,
    dry_run: bool,
    timestamp_unix_ns: int = 0,
) -> CampaignRunResult:
    resolved_artifact_root = _artifact_root(base=artifact_base, artifact_root=artifact_root)
    try:
        recorder = ArtifactRecorder(resolved_artifact_root)
        attempt_ref: ArtifactRef | None = None

        def record_attempt(case: GeneratedCase) -> None:
            nonlocal attempt_ref
            attempt_ref = recorder.append_generated_case_attempt(case)

        generated_results = invoke_generated_cases(
            corpus=corpus,
            helper=helper,
            seed=seed,
            mutator_sequence=mutator_sequence,
            max_cases=max_cases,
            abi=abi,
            timeout_ms=timeout_ms,
            lab_mode=True,
            before_invoke=record_attempt,
        )
        summary = summarize_invocation_results(
            run_id=run_id,
            artifact_root=str(resolved_artifact_root),
            results=generated_results,
            per_case_timeout_ms=timeout_ms,
            summary_path=str(resolved_artifact_root / "execution_summaries.json"),
            dry_run=dry_run,
        )
        result_ref: ArtifactRef | None = None
        for generated_result in generated_results:
            result_ref = recorder.append_generated_invocation_result(generated_result)
        if attempt_ref is None:
            raise CampaignError("campaign produced no generated case attempts")
        if result_ref is None:
            raise CampaignError("campaign produced no generated invocation results")
        summary_ref = recorder.append_execution_summary(summary)
        decision = decide_safety(executor_result=summary, monitor_events=())
        finding = finding_from_safety_stop(
            run_id=run_id,
            decision=decision,
            artifact_refs=(result_ref, summary_ref),
        )
        finding_ref: ArtifactRef | None = None
        if finding is not None:
            finding_ref = recorder.append_finding(
                OutputEnvelope(
                    schema=FINDING_SCHEMA,
                    schema_version=SCHEMA_VERSION,
                    producer=PRODUCER,
                    run_id=run_id,
                    timestamp_unix_ns=timestamp_unix_ns,
                    payload=finding.as_dict(),
                )
            )
    except (FindingBuildError, InvocationError, JsonIoError) as exc:
        raise CampaignError(f"campaign failed: {exc}") from exc
    return CampaignRunResult(
        summary=summary,
        attempt_ref=attempt_ref,
        summary_ref=summary_ref,
        result_ref=result_ref,
        should_stop=decision.should_stop,
        finding_ref=finding_ref,
    )


def _artifact_root(*, base: Path, artifact_root: str) -> Path:
    configured_root = Path(artifact_root)
    if configured_root.is_absolute():
        raise CampaignError("artifact_root must be relative")
    resolved_base = base.resolve()
    resolved_root = (resolved_base / configured_root).resolve()
    if not resolved_root.is_relative_to(resolved_base):
        raise CampaignError("artifact_root escapes artifact base")
    return resolved_root
