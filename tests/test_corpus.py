from __future__ import annotations

import json
from pathlib import Path

import pytest
from pytest import CaptureFixture

from syscallfuzz.cli import EXIT_ERROR, EXIT_OK, main, run_corpus_inspect
from syscallfuzz.corpus import CorpusLoadError, load_corpus
from syscallfuzz.domain.models import SyscallAbi
from syscallfuzz.presentation import ColorMode


def _write_corpus(path: Path, *, args: list[dict[str, object]] | None = None) -> None:
    path.write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "corpus_revision": "linux-6.8-x86_64@sha256:1111",
                "abi": "linux-x86_64",
                "syscalls": [
                    {
                        "case_id": "openat-empty-path",
                        "syscall": "openat",
                        "syscall_nr": 257,
                        "args": args
                        if args is not None
                        else [
                            {"name": "dfd", "type": "int", "value": "-100"},
                            {"name": "filename", "type": "cstring", "value": ""},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def test_load_corpus_parses_inert_syscall_cases(tmp_path: Path) -> None:
    corpus_path = tmp_path / "corpus.json"
    _write_corpus(corpus_path)

    corpus = load_corpus(corpus_path, expected_abi=SyscallAbi.LINUX_X86_64)

    assert corpus.corpus_revision == "linux-6.8-x86_64@sha256:1111"
    assert corpus.abi is SyscallAbi.LINUX_X86_64
    assert len(corpus.cases) == 1
    assert corpus.cases[0].syscall == "openat"
    assert corpus.cases[0].args[0].value == "-100"


def test_load_corpus_rejects_more_than_six_arguments(tmp_path: Path) -> None:
    corpus_path = tmp_path / "corpus.json"
    _write_corpus(
        corpus_path,
        args=[{"name": f"arg{index}", "type": "u64", "value": str(index)} for index in range(7)],
    )

    with pytest.raises(CorpusLoadError, match="at most 6"):
        load_corpus(corpus_path, expected_abi=SyscallAbi.LINUX_X86_64)


def test_load_corpus_rejects_wrong_abi(tmp_path: Path) -> None:
    corpus_path = tmp_path / "corpus.json"
    _write_corpus(corpus_path)
    payload = json.loads(corpus_path.read_text(encoding="utf-8"))
    payload["abi"] = "linux-arm64"
    corpus_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(CorpusLoadError, match="abi"):
        load_corpus(corpus_path, expected_abi=SyscallAbi.LINUX_X86_64)


def test_corpus_inspect_prints_summary_without_execution(
    tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    corpus_path = tmp_path / "corpus.json"
    _write_corpus(corpus_path)

    exit_code = run_corpus_inspect(
        corpus_path=corpus_path,
        expected_abi=SyscallAbi.LINUX_X86_64,
        json_output=False,
        color_mode=ColorMode.NEVER,
    )
    captured = capsys.readouterr()

    assert exit_code == EXIT_OK
    assert "1 case(s)" in captured.out
    assert not (tmp_path / "runs").exists()


def test_corpus_inspect_json_outputs_cases(tmp_path: Path, capsys: CaptureFixture[str]) -> None:
    corpus_path = tmp_path / "corpus.json"
    _write_corpus(corpus_path)

    exit_code = main(
        [
            "--color",
            "never",
            "corpus",
            "inspect",
            "--path",
            str(corpus_path),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == EXIT_OK
    assert payload["abi"] == "linux-x86_64"
    assert payload["syscalls"][0]["syscall"] == "openat"


def test_corpus_inspect_rejects_invalid_corpus(tmp_path: Path) -> None:
    corpus_path = tmp_path / "corpus.json"
    corpus_path.write_text("{}", encoding="utf-8")

    exit_code = run_corpus_inspect(
        corpus_path=corpus_path,
        expected_abi=SyscallAbi.LINUX_X86_64,
        json_output=False,
        color_mode=ColorMode.NEVER,
    )

    assert exit_code == EXIT_ERROR
