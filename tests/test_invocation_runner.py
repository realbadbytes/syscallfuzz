from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from syscallfuzz.domain.models import (
    GeneratedCase,
    NativeSyscallRequest,
    NativeSyscallResult,
    NativeSyscallStatus,
    SyscallAbi,
    SyscallArgument,
    SyscallCase,
    SyscallCorpus,
)
from syscallfuzz.invocation import InvocationError, invoke_generated_cases


@dataclass
class RecordingHelper:
    requests: list[NativeSyscallRequest] = field(
        default_factory=lambda: list[NativeSyscallRequest]()
    )

    def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
        self.requests.append(request)
        return NativeSyscallResult(
            case_id=request.case_id,
            syscall=request.syscall,
            syscall_nr=request.syscall_nr,
            status=NativeSyscallStatus.COMPLETED,
            return_value=0,
        )


def _corpus() -> SyscallCorpus:
    return SyscallCorpus(
        schema_version="1.0.0",
        corpus_revision="linux-6.8-x86_64@sha256:1111",
        abi=SyscallAbi.LINUX_X86_64,
        cases=(
            _case(case_id="openat-empty-path", syscall="openat", syscall_nr=257),
            _case(case_id="close-stdin", syscall="close", syscall_nr=3),
        ),
    )


def _case(*, case_id: str, syscall: str, syscall_nr: int) -> SyscallCase:
    return SyscallCase(
        case_id=case_id,
        syscall=syscall,
        syscall_nr=syscall_nr,
        args=(SyscallArgument(name="arg0", value_type="int", value="0"),),
    )


def test_invoke_generated_cases_delegates_lab_requests() -> None:
    helper = RecordingHelper()

    results = invoke_generated_cases(
        corpus=_corpus(),
        helper=helper,
        seed=1234,
        mutator_sequence=("boundary_integer",),
        max_cases=2,
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
    )

    assert len(results) == 2
    assert len(helper.requests) == 2
    assert helper.requests[0].case_id == results[0].generated_case.stream_case_id
    assert results[0].result.case_id == results[0].generated_case.stream_case_id
    assert results[0].result.status is NativeSyscallStatus.COMPLETED


def test_invoke_generated_cases_records_attempt_before_helper_call() -> None:
    events: list[str] = []

    class OrderingHelper:
        def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
            events.append(f"invoke:{request.case_id}")
            return NativeSyscallResult(
                case_id=request.case_id,
                syscall=request.syscall,
                syscall_nr=request.syscall_nr,
                status=NativeSyscallStatus.COMPLETED,
            )

    def before_invoke(case: GeneratedCase) -> None:
        events.append(f"attempt:{case.stream_case_id}")

    results = invoke_generated_cases(
        corpus=_corpus(),
        helper=OrderingHelper(),
        seed=1234,
        mutator_sequence=("boundary_integer",),
        max_cases=1,
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
        before_invoke=before_invoke,
    )

    assert events == [
        f"attempt:{results[0].generated_case.stream_case_id}",
        f"invoke:{results[0].generated_case.stream_case_id}",
    ]


def test_invoke_generated_cases_requires_lab_mode_before_helper_call() -> None:
    helper = RecordingHelper()

    with pytest.raises(InvocationError, match="lab mode"):
        invoke_generated_cases(
            corpus=_corpus(),
            helper=helper,
            seed=1234,
            mutator_sequence=("boundary_integer",),
            max_cases=1,
            abi=SyscallAbi.LINUX_X86_64,
            timeout_ms=250,
            lab_mode=False,
        )

    assert helper.requests == []


def test_invoke_generated_cases_rejects_invalid_generation_request() -> None:
    helper = RecordingHelper()

    with pytest.raises(InvocationError, match="could not generate cases"):
        invoke_generated_cases(
            corpus=_corpus(),
            helper=helper,
            seed=1234,
            mutator_sequence=(),
            max_cases=1,
            abi=SyscallAbi.LINUX_X86_64,
            timeout_ms=250,
            lab_mode=True,
        )

    assert helper.requests == []
