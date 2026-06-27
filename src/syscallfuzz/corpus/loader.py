from __future__ import annotations

from pathlib import Path
from typing import cast

from syscallfuzz.domain.models import SyscallAbi, SyscallArgument, SyscallCase, SyscallCorpus
from syscallfuzz.storage import JsonIoError, read_json_object, validate_corpus
from syscallfuzz.storage.schemas import SchemaLoadError


class CorpusLoadError(RuntimeError):
    pass


def load_corpus(path: Path, *, expected_abi: SyscallAbi) -> SyscallCorpus:
    try:
        payload = read_json_object(path)
        validate_corpus(payload)
        corpus = _corpus_from_payload(payload)
    except (JsonIoError, SchemaLoadError, ValueError) as exc:
        raise CorpusLoadError(f"could not load syscall corpus: {exc}") from exc
    if corpus.abi is not expected_abi:
        raise CorpusLoadError(
            f"corpus ABI {corpus.abi.value!r} does not match expected ABI {expected_abi.value!r}"
        )
    return corpus


def _corpus_from_payload(payload: dict[str, object]) -> SyscallCorpus:
    return SyscallCorpus(
        schema_version=_required_str(payload, "schema_version"),
        corpus_revision=_required_str(payload, "corpus_revision"),
        abi=SyscallAbi(_required_str(payload, "abi")),
        cases=_cases_from_payload(payload),
    )


def _cases_from_payload(payload: dict[str, object]) -> tuple[SyscallCase, ...]:
    raw_cases = payload.get("syscalls")
    if not isinstance(raw_cases, list):
        raise ValueError("syscalls must be an array")
    case_values = cast("list[object]", raw_cases)
    cases: list[SyscallCase] = []
    for index, raw_case in enumerate(case_values):
        if not isinstance(raw_case, dict):
            raise ValueError(f"syscalls[{index}] must be an object")
        case_payload = cast("dict[str, object]", raw_case)
        cases.append(
            SyscallCase(
                case_id=_required_str(case_payload, "case_id"),
                syscall=_required_str(case_payload, "syscall"),
                syscall_nr=_required_int(case_payload, "syscall_nr"),
                args=_arguments_from_payload(case_payload, case_index=index),
            )
        )
    return tuple(cases)


def _arguments_from_payload(
    payload: dict[str, object], *, case_index: int
) -> tuple[SyscallArgument, ...]:
    raw_arguments = payload.get("args")
    if not isinstance(raw_arguments, list):
        raise ValueError(f"syscalls[{case_index}].args must be an array")
    argument_values = cast("list[object]", raw_arguments)
    arguments: list[SyscallArgument] = []
    for index, raw_argument in enumerate(argument_values):
        if not isinstance(raw_argument, dict):
            raise ValueError(f"syscalls[{case_index}].args[{index}] must be an object")
        argument_payload = cast("dict[str, object]", raw_argument)
        arguments.append(
            SyscallArgument(
                name=_required_str(argument_payload, "name"),
                value_type=_required_str(argument_payload, "type"),
                value=_required_string_value(argument_payload, "value"),
            )
        )
    return tuple(arguments)


def _required_str(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _required_string_value(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def _required_int(payload: dict[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer")
    return value
