from __future__ import annotations

from typing import Protocol, runtime_checkable

from syscallfuzz.domain.models import NativeSyscallRequest, NativeSyscallResult


@runtime_checkable
class NativeSyscallInvoker(Protocol):
    def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
        raise NotImplementedError
