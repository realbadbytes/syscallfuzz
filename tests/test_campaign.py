from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pytest import CaptureFixture

from syscallfuzz.campaign import run_dry_run_campaign, run_lab_campaign
from syscallfuzz.cli import EXIT_ERROR, EXIT_OK, main, run_campaign
from syscallfuzz.corpus import load_corpus
from syscallfuzz.domain.models import (
    NativeSyscallRequest,
    NativeSyscallResult,
    NativeSyscallStatus,
    SyscallAbi,
)
from syscallfuzz.presentation import ColorMode


@dataclass
class RecordingLiveHelper:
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
class AttemptFileCheckingHelper:
    artifact_root: Path

    def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
        attempts_path = self.artifact_root / "generated_case_attempts.json"
        attempts = json.loads(attempts_path.read_text(encoding="utf-8"))
        assert request.case_id in json.dumps(attempts, sort_keys=True)
        return NativeSyscallResult(
            case_id=request.case_id,
            syscall=request.syscall,
            syscall_nr=request.syscall_nr,
            status=NativeSyscallStatus.COMPLETED,
            return_value=0,
        )


@dataclass
class FailingLiveHelper:
    def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
        return NativeSyscallResult(
            case_id=request.case_id,
            syscall=request.syscall,
            syscall_nr=request.syscall_nr,
            status=NativeSyscallStatus.FAILED,
            errno=2,
            detail="synthetic syscall failure",
        )


@dataclass
class TimedOutLiveHelper:
    def invoke(self, request: NativeSyscallRequest) -> NativeSyscallResult:
        return NativeSyscallResult(
            case_id=request.case_id,
            syscall=request.syscall,
            syscall_nr=request.syscall_nr,
            status=NativeSyscallStatus.TIMED_OUT,
            detail="synthetic timeout",
        )


def test_dry_run_campaign_records_results_and_summary(tmp_path: Path) -> None:
    corpus = load_corpus(Path("examples/minimal_corpus.json"), expected_abi=SyscallAbi.LINUX_X86_64)

    result = run_dry_run_campaign(
        corpus=corpus,
        artifact_base=tmp_path,
        artifact_root="runs/campaign",
        run_id="campaign-1",
        seed=1234,
        mutator_sequence=("boundary_integer",),
        max_cases=2,
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
    )
    artifact_root = tmp_path / "runs" / "campaign"
    generated_records = (artifact_root / "generated_invocation_results.json").read_text(
        encoding="utf-8"
    )
    summary_records = (artifact_root / "execution_summaries.json").read_text(encoding="utf-8")
    attempt_records = (artifact_root / "generated_case_attempts.json").read_text(encoding="utf-8")

    assert result.summary.executed_cases == 2
    assert result.summary.dry_run is True
    assert result.attempt_ref.path == "generated_case_attempts.json"
    assert result.result_ref.path == "generated_invocation_results.json"
    assert result.summary_ref.path == "execution_summaries.json"
    assert '"stream_case_id"' in attempt_records
    assert '"status": "dry_run"' in generated_records
    assert '"dry_run": true' in summary_records
    assert '"executed_cases": 2' in summary_records


def test_dry_run_campaign_rejects_artifact_escape(tmp_path: Path) -> None:
    corpus = load_corpus(Path("examples/minimal_corpus.json"), expected_abi=SyscallAbi.LINUX_X86_64)

    exit_code = run_campaign(
        corpus_path=Path("examples/minimal_corpus.json"),
        artifact_base=tmp_path,
        artifact_root="../outside",
        run_id="campaign-1",
        expected_abi=corpus.abi,
        seed=1234,
        max_cases=1,
        timeout_ms=250,
        mutator_sequence=("boundary_integer",),
        execute_lab=False,
        json_output=False,
        color_mode=ColorMode.NEVER,
    )

    assert exit_code == EXIT_ERROR
    assert not (tmp_path.parent / "outside").exists()


def test_campaign_cli_writes_json_summary(tmp_path: Path, capsys: CaptureFixture[str]) -> None:
    exit_code = main(
        [
            "--color",
            "never",
            "campaign",
            "run",
            "--corpus",
            "examples/minimal_corpus.json",
            "--artifact-base",
            str(tmp_path),
            "--artifact-root",
            "runs/campaign",
            "--run-id",
            "campaign-1",
            "--seed",
            "1234",
            "--max-cases",
            "1",
            "--timeout-ms",
            "250",
            "--mutator",
            "boundary_integer",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    summary = cast("dict[str, object]", payload["summary"])

    assert exit_code == EXIT_OK
    assert summary["dry_run"] is True
    assert summary["executed_cases"] == 1
    assert (tmp_path / "runs" / "campaign" / "generated_case_attempts.json").exists()
    assert (tmp_path / "runs" / "campaign" / "generated_invocation_results.json").exists()


def test_campaign_live_execution_uses_helper(tmp_path: Path) -> None:
    helper = RecordingLiveHelper()

    exit_code = run_campaign(
        corpus_path=Path("examples/minimal_corpus.json"),
        artifact_base=tmp_path,
        artifact_root="runs/campaign",
        run_id="campaign-1",
        expected_abi=SyscallAbi.LINUX_X86_64,
        seed=1234,
        max_cases=1,
        timeout_ms=250,
        mutator_sequence=("boundary_integer",),
        execute_lab=True,
        json_output=False,
        color_mode=ColorMode.NEVER,
        live_helper=helper,
    )
    summary_records = (tmp_path / "runs" / "campaign" / "execution_summaries.json").read_text(
        encoding="utf-8"
    )

    assert exit_code == EXIT_OK
    assert helper.request is not None
    assert helper.request.lab_mode is True
    assert '"dry_run": false' in summary_records


def test_lab_campaign_writes_attempt_before_helper_invocation(tmp_path: Path) -> None:
    corpus = load_corpus(Path("examples/minimal_corpus.json"), expected_abi=SyscallAbi.LINUX_X86_64)
    artifact_root = tmp_path / "runs" / "campaign"

    result = run_lab_campaign(
        corpus=corpus,
        artifact_base=tmp_path,
        artifact_root="runs/campaign",
        run_id="campaign-1",
        seed=1234,
        mutator_sequence=("boundary_integer",),
        max_cases=1,
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        helper=AttemptFileCheckingHelper(artifact_root),
    )

    assert result.attempt_ref.path == "generated_case_attempts.json"
    assert result.summary.executed_cases == 1


def test_lab_campaign_emits_finding_for_failed_syscall(tmp_path: Path) -> None:
    corpus = load_corpus(Path("examples/minimal_corpus.json"), expected_abi=SyscallAbi.LINUX_X86_64)

    result = run_lab_campaign(
        corpus=corpus,
        artifact_base=tmp_path,
        artifact_root="runs/campaign",
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        seed=1234,
        mutator_sequence=("boundary_integer",),
        max_cases=1,
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        helper=FailingLiveHelper(),
    )
    findings = json.loads(
        (tmp_path / "runs" / "campaign" / "findings.json").read_text(encoding="utf-8")
    )
    finding = findings[0]

    assert result.should_stop is True
    assert result.finding_ref is not None
    assert result.summary.failed_cases == 1
    assert finding["payload"]["kind"] == "crash"
    assert len(finding["payload"]["artifact_refs"]) == 2


def test_lab_campaign_emits_finding_for_timed_out_syscall(tmp_path: Path) -> None:
    corpus = load_corpus(Path("examples/minimal_corpus.json"), expected_abi=SyscallAbi.LINUX_X86_64)

    result = run_lab_campaign(
        corpus=corpus,
        artifact_base=tmp_path,
        artifact_root="runs/campaign",
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        seed=1234,
        mutator_sequence=("boundary_integer",),
        max_cases=1,
        abi=SyscallAbi.LINUX_X86_64,
        timeout_ms=250,
        helper=TimedOutLiveHelper(),
    )
    findings = json.loads(
        (tmp_path / "runs" / "campaign" / "findings.json").read_text(encoding="utf-8")
    )
    finding = findings[0]

    assert result.should_stop is True
    assert result.finding_ref is not None
    assert result.summary.timed_out_cases == 1
    assert finding["payload"]["kind"] == "timeout"


def test_campaign_returns_safety_stop_for_failed_syscall(tmp_path: Path) -> None:
    exit_code = run_campaign(
        corpus_path=Path("examples/minimal_corpus.json"),
        artifact_base=tmp_path,
        artifact_root="runs/campaign",
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        expected_abi=SyscallAbi.LINUX_X86_64,
        seed=1234,
        max_cases=1,
        timeout_ms=250,
        mutator_sequence=("boundary_integer",),
        execute_lab=True,
        json_output=False,
        color_mode=ColorMode.NEVER,
        live_helper=FailingLiveHelper(),
    )

    assert exit_code == EXIT_ERROR
