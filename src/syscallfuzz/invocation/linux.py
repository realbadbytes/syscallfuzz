from __future__ import annotations

import ctypes
import multiprocessing
import platform
from multiprocessing.connection import Connection
from typing import Protocol

from syscallfuzz.domain.models import (
    NativeSyscallRequest,
    NativeSyscallResult,
    NativeSyscallStatus,
    SyscallAbi,
    SyscallArgument,
)
from syscallfuzz.invocation.guarded import InvocationError

_SUPPORTED_MACHINES = frozenset(("x86_64", "amd64"))
_SIGNED_INTEGER_TYPES = frozenset(("int", "long", "i32", "i64", "s32", "s64", "fd"))
_UNSIGNED_INTEGER_TYPES = frozenset(("uint", "u32", "u64", "size_t", "flags", "mode"))
_POINTER_TYPES = frozenset(("pointer", "ptr"))
_BUFFER_TYPES = frozenset(("buffer", "bytes"))
_OUT_BUFFER_TYPES = frozenset(("out_buffer", "out"))
_CLEANUP_TIMEOUT_SECONDS = 0.1


class ProcessHandle(Protocol):
    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def join(self, timeout: float | None = None) -> None: ...

    def is_alive(self) -> bool: ...


class LinuxNativeSyscallInvoker:
    def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
        _validate_request(request)
        context = multiprocessing.get_context("fork")
        parent_connection, child_connection = context.Pipe(duplex=False)
        process = context.Process(target=_invoke_child, args=(request, child_connection))
        process.start()
        child_connection.close()
        try:
            process.join(request.timeout_ms / 1000)
            if process.is_alive():
                stop_process(process)
                return NativeSyscallResult(
                    case_id=request.case_id,
                    syscall=request.syscall,
                    syscall_nr=request.syscall_nr,
                    status=NativeSyscallStatus.TIMED_OUT,
                    detail="native syscall timed out",
                )
            if parent_connection.poll():
                result = parent_connection.recv()
                if isinstance(result, NativeSyscallResult):
                    return result
            return NativeSyscallResult(
                case_id=request.case_id,
                syscall=request.syscall,
                syscall_nr=request.syscall_nr,
                status=NativeSyscallStatus.FAILED,
                detail=f"native syscall helper exited without a result: {process.exitcode}",
            )
        finally:
            parent_connection.close()


def stop_process(process: ProcessHandle) -> None:
    process.terminate()
    process.join(_CLEANUP_TIMEOUT_SECONDS)
    if process.is_alive():
        process.kill()
        process.join(_CLEANUP_TIMEOUT_SECONDS)


def _validate_request(request: NativeSyscallRequest) -> None:
    if not request.lab_mode:
        raise InvocationError("linux native syscall helper requires lab mode")
    if request.abi is not SyscallAbi.LINUX_X86_64:
        raise InvocationError("linux native syscall helper supports only linux-x86_64")
    if platform.system() != "Linux":
        raise InvocationError("linux native syscall helper requires Linux")
    if platform.machine().lower() not in _SUPPORTED_MACHINES:
        raise InvocationError("linux native syscall helper requires x86_64")
    for argument in request.args:
        _validate_argument(argument)


def _validate_argument(argument: SyscallArgument) -> None:
    value_type = argument.value_type
    if value_type in _SIGNED_INTEGER_TYPES:
        _int_from_value(argument.value, name=argument.name)
        return
    if value_type in _UNSIGNED_INTEGER_TYPES or value_type in _POINTER_TYPES:
        value = _int_from_value(argument.value, name=argument.name)
        if value < 0:
            raise InvocationError(f"{argument.name} must be non-negative")
        return
    if value_type == "cstring":
        return
    if value_type in _BUFFER_TYPES:
        _bytes_from_value(argument.value)
        return
    if value_type in _OUT_BUFFER_TYPES:
        size = _int_from_value(argument.value, name=argument.name)
        if size < 1:
            raise InvocationError(f"{argument.name} out_buffer size must be at least 1")
        return
    raise InvocationError(f"unsupported syscall argument type: {value_type}")


def _invoke_child(request: NativeSyscallRequest, connection: Connection) -> None:
    try:
        connection.send(_invoke_with_libc(request))
    except (InvocationError, OSError, ValueError) as exc:
        connection.send(
            NativeSyscallResult(
                case_id=request.case_id,
                syscall=request.syscall,
                syscall_nr=request.syscall_nr,
                status=NativeSyscallStatus.FAILED,
                detail=str(exc),
            )
        )
    finally:
        connection.close()


def _invoke_with_libc(request: NativeSyscallRequest) -> NativeSyscallResult:
    libc = ctypes.CDLL(None, use_errno=True)
    syscall = libc.syscall
    syscall.restype = ctypes.c_long
    values, buffers = _ctypes_arguments(request.args)
    ctypes.set_errno(0)
    return_value = int(syscall(ctypes.c_long(request.syscall_nr), *values))
    syscall_errno = ctypes.get_errno()
    if return_value == -1 and syscall_errno != 0:
        return NativeSyscallResult(
            case_id=request.case_id,
            syscall=request.syscall,
            syscall_nr=request.syscall_nr,
            status=NativeSyscallStatus.FAILED,
            return_value=return_value,
            errno=syscall_errno,
            detail="native syscall returned an error",
        )
    _ = buffers
    return NativeSyscallResult(
        case_id=request.case_id,
        syscall=request.syscall,
        syscall_nr=request.syscall_nr,
        status=NativeSyscallStatus.COMPLETED,
        return_value=return_value,
    )


def _ctypes_arguments(
    arguments: tuple[SyscallArgument, ...],
) -> tuple[list[ctypes.c_long | ctypes.c_void_p], list[ctypes.Array[ctypes.c_char]]]:
    values: list[ctypes.c_long | ctypes.c_void_p] = []
    buffers: list[ctypes.Array[ctypes.c_char]] = []
    for argument in arguments:
        if argument.value_type in _SIGNED_INTEGER_TYPES | _UNSIGNED_INTEGER_TYPES:
            values.append(ctypes.c_long(_int_from_value(argument.value, name=argument.name)))
        elif argument.value_type in _POINTER_TYPES:
            values.append(ctypes.c_void_p(_int_from_value(argument.value, name=argument.name)))
        elif argument.value_type == "cstring":
            buffer = ctypes.create_string_buffer(argument.value.encode("utf-8"))
            buffers.append(buffer)
            values.append(ctypes.c_void_p(ctypes.addressof(buffer)))
        elif argument.value_type in _BUFFER_TYPES:
            buffer = ctypes.create_string_buffer(_bytes_from_value(argument.value))
            buffers.append(buffer)
            values.append(ctypes.c_void_p(ctypes.addressof(buffer)))
        elif argument.value_type in _OUT_BUFFER_TYPES:
            size = _int_from_value(argument.value, name=argument.name)
            buffer = ctypes.create_string_buffer(size)
            buffers.append(buffer)
            values.append(ctypes.c_void_p(ctypes.addressof(buffer)))
        else:
            raise InvocationError(f"unsupported syscall argument type: {argument.value_type}")
    return values, buffers


def _int_from_value(value: str, *, name: str) -> int:
    try:
        return int(value, 0)
    except ValueError as exc:
        raise InvocationError(f"{name} must be an integer") from exc


def _bytes_from_value(value: str) -> bytes:
    if value.startswith("hex:"):
        try:
            return bytes.fromhex(value.removeprefix("hex:"))
        except ValueError as exc:
            raise InvocationError("buffer value must be valid hex") from exc
    return value.encode("utf-8")
