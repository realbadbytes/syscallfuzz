from __future__ import annotations

from collections.abc import Callable, Sequence

from syscallfuzz.domain.invocation import NativeSyscallInvoker
from syscallfuzz.domain.models import (
    ExecutorRunResult,
    GeneratedCase,
    GeneratedInvocationResult,
    NativeSyscallStatus,
    SyscallAbi,
    SyscallCorpus,
)
from syscallfuzz.generator import CaseGeneratorError, generate_case_stream
from syscallfuzz.invocation.guarded import (
    GuardedNativeSyscallInvoker,
    InvocationError,
    request_from_case,
)


def invoke_generated_cases(
    *,
    corpus: SyscallCorpus,
    helper: NativeSyscallInvoker,
    seed: int,
    mutator_sequence: Sequence[str],
    max_cases: int,
    abi: SyscallAbi,
    timeout_ms: int,
    lab_mode: bool,
    before_invoke: Callable[[GeneratedCase], None] | None = None,
) -> tuple[GeneratedInvocationResult, ...]:
    if not lab_mode:
        raise InvocationError("native syscall invocation requires lab mode")
    try:
        generated_cases = generate_case_stream(
            corpus=corpus,
            seed=seed,
            mutator_sequence=mutator_sequence,
            max_cases=max_cases,
        )
    except CaseGeneratorError as exc:
        raise InvocationError(f"could not generate cases: {exc}") from exc

    invoker = GuardedNativeSyscallInvoker(helper=helper)
    results: list[GeneratedInvocationResult] = []
    for generated_case in generated_cases:
        request = request_from_case(
            generated_case.case,
            abi=abi,
            timeout_ms=timeout_ms,
            lab_mode=lab_mode,
            case_id_override=generated_case.stream_case_id,
        )
        if before_invoke is not None:
            before_invoke(generated_case)
        results.append(
            GeneratedInvocationResult(
                generated_case=generated_case,
                result=invoker.invoke(request),
            )
        )
    return tuple(results)


def summarize_invocation_results(
    *,
    run_id: str,
    artifact_root: str,
    results: Sequence[GeneratedInvocationResult],
    per_case_timeout_ms: int,
    summary_path: str,
    dry_run: bool = False,
) -> ExecutorRunResult:
    if not run_id:
        raise InvocationError("run_id must be non-empty")
    if not artifact_root:
        raise InvocationError("artifact_root must be non-empty")
    if per_case_timeout_ms < 1:
        raise InvocationError("per_case_timeout_ms must be at least 1")
    timed_out_cases = sum(
        1 for result in results if result.result.status is NativeSyscallStatus.TIMED_OUT
    )
    failed_cases = sum(
        1 for result in results if result.result.status is NativeSyscallStatus.FAILED
    )
    return ExecutorRunResult(
        run_id=run_id,
        artifact_root=artifact_root,
        dry_run=dry_run,
        planned_cases=len(results),
        per_case_timeout_ms=per_case_timeout_ms,
        executed_cases=len(results),
        timed_out_cases=timed_out_cases,
        summary_path=summary_path,
        failed_cases=failed_cases,
    )
