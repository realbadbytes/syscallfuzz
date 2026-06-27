from __future__ import annotations

from syscallfuzz.domain.models import NativeSyscallRequest, NativeSyscallResult, NativeSyscallStatus


class DryRunNativeSyscallInvoker:
    def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
        return NativeSyscallResult(
            case_id=request.case_id,
            syscall=request.syscall,
            syscall_nr=request.syscall_nr,
            status=NativeSyscallStatus.DRY_RUN,
            detail="dry-run: native syscall was not invoked",
        )
