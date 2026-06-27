from __future__ import annotations

import json
from pathlib import Path

import pytest
from pytest import CaptureFixture

from syscallfuzz.cli import EXIT_ERROR, EXIT_OK, main, run_corpus_stream
from syscallfuzz.domain.models import SyscallAbi, SyscallArgument, SyscallCase, SyscallCorpus
from syscallfuzz.generator import CaseGeneratorError, generate_case_stream
from syscallfuzz.presentation import ColorMode


def _corpus() -> SyscallCorpus:
    return SyscallCorpus(
        schema_version="1.0.0",
        corpus_revision="linux-6.8-x86_64@sha256:1111",
        abi=SyscallAbi.LINUX_X86_64,
        cases=(
            _case(case_id="openat-empty-path", syscall="openat", syscall_nr=257),
            _case(case_id="close-stdin", syscall="close", syscall_nr=3),
            _case(case_id="getpid", syscall="getpid", syscall_nr=39),
        ),
    )


def _case(*, case_id: str, syscall: str, syscall_nr: int) -> SyscallCase:
    return SyscallCase(
        case_id=case_id,
        syscall=syscall,
        syscall_nr=syscall_nr,
        args=(SyscallArgument(name="arg0", value_type="int", value="0"),),
    )


def _write_corpus(path: Path) -> None:
    path.write_text(json.dumps(_corpus().as_dict()), encoding="utf-8")


def test_generate_case_stream_is_replayable_for_same_inputs() -> None:
    first = generate_case_stream(
        corpus=_corpus(),
        seed=1234,
        mutator_sequence=("boundary_integer", "flag_combination"),
        max_cases=5,
    )
    second = generate_case_stream(
        corpus=_corpus(),
        seed=1234,
        mutator_sequence=("boundary_integer", "flag_combination"),
        max_cases=5,
    )

    assert first == second
    assert [case.case_index for case in first] == [0, 1, 2, 3, 4]
    assert [case.source_case_id for case in first] == [
        "openat-empty-path",
        "openat-empty-path",
        "getpid",
        "getpid",
        "openat-empty-path",
    ]


def test_generate_case_stream_records_stable_stream_ids() -> None:
    generated = generate_case_stream(
        corpus=_corpus(),
        seed=1234,
        mutator_sequence=("boundary_integer",),
        max_cases=2,
    )

    assert [case.stream_case_id for case in generated] == [
        "linux-6.8-x86_64@sha256:1111:sha256-slot@1:case:0:3fedca187eb886c2",
        "linux-6.8-x86_64@sha256:1111:sha256-slot@1:case:1:7afc5f3310870251",
    ]


def test_generate_case_stream_rejects_invalid_budget() -> None:
    with pytest.raises(CaseGeneratorError, match="max_cases"):
        generate_case_stream(
            corpus=_corpus(),
            seed=1234,
            mutator_sequence=("boundary_integer",),
            max_cases=0,
        )


def test_generate_case_stream_rejects_empty_mutators() -> None:
    with pytest.raises(CaseGeneratorError, match="mutator_sequence"):
        generate_case_stream(corpus=_corpus(), seed=1234, mutator_sequence=(), max_cases=1)


def test_corpus_stream_cli_outputs_generated_cases(
    tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    corpus_path = tmp_path / "corpus.json"
    _write_corpus(corpus_path)

    exit_code = main(
        [
            "--color",
            "never",
            "corpus",
            "stream",
            "--path",
            str(corpus_path),
            "--seed",
            "1234",
            "--max-cases",
            "2",
            "--mutator",
            "boundary_integer",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == EXIT_OK
    assert len(payload) == 2
    assert payload[0]["case_index"] == 0
    assert "case" in payload[0]


def test_corpus_stream_does_not_execute_or_write_run_artifacts(
    tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    corpus_path = tmp_path / "corpus.json"
    _write_corpus(corpus_path)

    exit_code = run_corpus_stream(
        corpus_path=corpus_path,
        expected_abi=SyscallAbi.LINUX_X86_64,
        seed=1234,
        max_cases=2,
        mutator_sequence=("boundary_integer",),
        json_output=False,
        color_mode=ColorMode.NEVER,
    )
    captured = capsys.readouterr()

    assert exit_code == EXIT_OK
    assert "2 case(s)" in captured.out
    assert not (tmp_path / "runs").exists()


def test_corpus_stream_rejects_invalid_generation_request(tmp_path: Path) -> None:
    corpus_path = tmp_path / "corpus.json"
    _write_corpus(corpus_path)

    exit_code = run_corpus_stream(
        corpus_path=corpus_path,
        expected_abi=SyscallAbi.LINUX_X86_64,
        seed=1234,
        max_cases=0,
        mutator_sequence=("boundary_integer",),
        json_output=False,
        color_mode=ColorMode.NEVER,
    )

    assert exit_code == EXIT_ERROR
