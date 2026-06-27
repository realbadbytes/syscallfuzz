from __future__ import annotations

import platform
from dataclasses import dataclass

import pytest

from syscallfuzz.domain.models import (
    NativeSyscallRequest,
    NativeSyscallResult,
    NativeSyscallStatus,
    SyscallAbi,
    SyscallArgument,
    SyscallCase,
)
from syscallfuzz.invocation import (
    GuardedNativeSyscallInvoker,
    InvocationError,
    LinuxNativeSyscallInvoker,
    request_from_case,
)
from syscallfuzz.invocation import linux as linux_invocation


@dataclass
class RecordingHelper:
    request: NativeSyscallRequest | None = None

    def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
        self.request = request
        return NativeSyscallResult(
            case_id=request.case_id,
            syscall=request.syscall,
            syscall_nr=request.syscall_nr,
            status=NativeSyscallStatus.COMPLETED,
            return_value=0,
        )


@dataclass
class FakeHungProcess:
    terminated: bool = False
    killed: bool = False

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True

    def join(self, timeout: float | None = None) -> None:
        _ = timeout

    def is_alive(self) -> bool:
        return True


def _case(*, args: tuple[SyscallArgument, ...] | None = None) -> SyscallCase:
    return SyscallCase(
        case_id="openat-empty-path",
        syscall="openat",
        syscall_nr=257,
        args=args
        if args is not None
        else (
            SyscallArgument(name="dfd", value_type="int", value="-100"),
            SyscallArgument(name="filename", value_type="cstring", value=""),
        ),
    )


def test_request_from_case_preserves_syscall_case_data() -> None:
    request = request_from_case(
        _case(),
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
    )

    assert request.case_id == "openat-empty-path"
    assert request.abi is SyscallAbi.LINUX_X86_64
    assert request.syscall == "openat"
    assert request.syscall_nr == 257
    assert request.args[1].value == ""
    assert request.lab_mode is True


def test_request_from_case_accepts_stream_case_id_override() -> None:
    request = request_from_case(
        _case(),
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
        case_id_override="stream-case-0",
    )

    assert request.case_id == "stream-case-0"


def test_request_from_case_rejects_invalid_timeout() -> None:
    with pytest.raises(InvocationError, match="timeout_ms"):
        request_from_case(_case(), abi=SyscallAbi.LINUX_X86_64, timeout_ms=0)


def test_request_from_case_rejects_more_than_six_arguments() -> None:
    arguments = tuple(
        SyscallArgument(name=f"arg{index}", value_type="u64", value=str(index))
        for index in range(7)
    )

    with pytest.raises(InvocationError, match="too many arguments"):
        request_from_case(_case(args=arguments), abi=SyscallAbi.LINUX_X86_64, timeout_ms=250)


def test_guarded_invoker_requires_lab_mode() -> None:
    helper = RecordingHelper()
    request = request_from_case(
        _case(),
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=False,
    )

    with pytest.raises(InvocationError, match="lab mode"):
        GuardedNativeSyscallInvoker(helper=helper).invoke(request)

    assert helper.request is None


def test_guarded_invoker_delegates_to_helper() -> None:
    helper = RecordingHelper()
    request = request_from_case(
        _case(),
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
    )

    result = GuardedNativeSyscallInvoker(helper=helper).invoke(request)

    assert helper.request == request
    assert result.status is NativeSyscallStatus.COMPLETED
    assert result.return_value == 0


def test_linux_native_invoker_rejects_unsupported_argument_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(linux_invocation.platform, "system", lambda: "Linux")
    monkeypatch.setattr(linux_invocation.platform, "machine", lambda: "x86_64")
    request = request_from_case(
        _case(args=(SyscallArgument(name="opaque", value_type="blob", value="0"),)),
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
    )

    with pytest.raises(InvocationError, match="unsupported syscall argument type"):
        LinuxNativeSyscallInvoker().invoke(request)


def test_linux_native_invoker_rejects_invalid_pointer_integer() -> None:
    request = request_from_case(
        _case(args=(SyscallArgument(name="ptr", value_type="pointer", value="nope"),)),
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
    )

    with pytest.raises(InvocationError, match="ptr must be an integer"):
        LinuxNativeSyscallInvoker().invoke(request)


def test_linux_native_invoker_rejects_invalid_out_buffer_size() -> None:
    request = request_from_case(
        _case(args=(SyscallArgument(name="buf", value_type="out_buffer", value="nope"),)),
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
    )

    with pytest.raises(InvocationError, match="buf must be an integer"):
        LinuxNativeSyscallInvoker().invoke(request)


def test_linux_native_timeout_cleanup_escalates_to_kill() -> None:
    process = FakeHungProcess()

    linux_invocation.stop_process(process)

    assert process.terminated is True
    assert process.killed is True


def test_linux_native_invoker_runs_safe_zero_arg_syscall() -> None:
    if platform.system() != "Linux" or platform.machine().lower() not in ("x86_64", "amd64"):
        pytest.skip("linux x86_64 syscall smoke")
    request = request_from_case(
        SyscallCase(case_id="getpid", syscall="getpid", syscall_nr=39, args=()),
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
    )

    result = LinuxNativeSyscallInvoker().invoke(request)

    assert result.status is NativeSyscallStatus.COMPLETED
    assert result.return_value is not None
    assert result.return_value > 0


def test_linux_native_invoker_passes_out_buffer_pointer_to_getcwd() -> None:
    if platform.system() != "Linux" or platform.machine().lower() not in ("x86_64", "amd64"):
        pytest.skip("linux x86_64 syscall smoke")
    request = request_from_case(
        SyscallCase(
            case_id="getcwd-out-buffer",
            syscall="getcwd",
            syscall_nr=79,
            args=(
                SyscallArgument(name="buf", value_type="out_buffer", value="4096"),
                SyscallArgument(name="size", value_type="size_t", value="4096"),
            ),
        ),
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        lab_mode=True,
    )

    result = LinuxNativeSyscallInvoker().invoke(request)

    assert result.status is NativeSyscallStatus.COMPLETED
    assert result.return_value is not None
    assert result.return_value > 0
