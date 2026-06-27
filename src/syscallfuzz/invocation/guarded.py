from __future__ import annotations

from dataclasses import dataclass

from syscallfuzz.domain.invocation import NativeSyscallInvoker
from syscallfuzz.domain.models import (
    NativeSyscallRequest,
    NativeSyscallResult,
    SyscallAbi,
    SyscallCase,
)

MAX_SYSCALL_ARGUMENTS = 6


class InvocationError(RuntimeError):
    pass


@dataclass(frozen=True)
class GuardedNativeSyscallInvoker:
    helper: NativeSyscallInvoker

    def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
        if not request.lab_mode:
            raise InvocationError("native syscall invocation requires lab mode")
        return self.helper.invoke(request)


def request_from_case(
    case: SyscallCase,
    *,
    abi: SyscallAbi,
    timeout_ms: int,
    lab_mode: bool = False,
    case_id_override: str | None = None,
) -> NativeSyscallRequest:
    request_case_id = case_id_override if case_id_override is not None else case.case_id
    if not request_case_id:
        raise InvocationError("case_id must be non-empty")
    if not case.syscall:
        raise InvocationError("syscall must be non-empty")
    if case.syscall_nr < 0:
        raise InvocationError("syscall_nr must be at least 0")
    if len(case.args) > MAX_SYSCALL_ARGUMENTS:
        raise InvocationError("syscall case has too many arguments")
    if timeout_ms < 1:
        raise InvocationError("timeout_ms must be at least 1")
    return NativeSyscallRequest(
        case_id=request_case_id,
        abi=abi,
        syscall=case.syscall,
        syscall_nr=case.syscall_nr,
        args=case.args,
        timeout_ms=timeout_ms,
        lab_mode=lab_mode,
    )
