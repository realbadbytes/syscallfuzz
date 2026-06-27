from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from syscallfuzz.cli import EXIT_ERROR, EXIT_OK, main, run_orchestrate
from syscallfuzz.domain.models import ExecutorRunRequest, ExecutorRunResult
from syscallfuzz.orchestration import OrchestrationError, SingleRunOrchestrator
from syscallfuzz.presentation import ColorMode


@dataclass(frozen=True)
class TimeoutExecutor:
    artifact_root: Path

    def run(self, request: ExecutorRunRequest) -> ExecutorRunResult:
        return ExecutorRunResult(
            run_id=request.run_id,
            artifact_root=str(self.artifact_root),
            dry_run=False,
            planned_cases=request.max_cases,
            per_case_timeout_ms=request.per_case_timeout_ms,
            executed_cases=1,
            timed_out_cases=1,
            summary_path=str(self.artifact_root / "execution_summary.json"),
        )


@dataclass(frozen=True)
class WrongRunExecutor:
    artifact_root: Path

    def run(self, request: ExecutorRunRequest) -> ExecutorRunResult:
        return ExecutorRunResult(
            run_id="00000000-0000-4000-8000-000000000001",
            artifact_root=str(self.artifact_root),
            dry_run=False,
            planned_cases=request.max_cases,
            per_case_timeout_ms=request.per_case_timeout_ms,
            executed_cases=1,
            timed_out_cases=0,
            summary_path=str(self.artifact_root / "execution_summary.json"),
        )


@dataclass(frozen=True)
class WrongArtifactRootExecutor:
    artifact_root: Path

    def run(self, request: ExecutorRunRequest) -> ExecutorRunResult:
        return ExecutorRunResult(
            run_id=request.run_id,
            artifact_root=str(self.artifact_root),
            dry_run=False,
            planned_cases=request.max_cases,
            per_case_timeout_ms=request.per_case_timeout_ms,
            executed_cases=1,
            timed_out_cases=0,
            summary_path=str(self.artifact_root / "execution_summary.json"),
        )


def _write_manifest(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "payload": {
                    "artifact_root": "runs/test",
                    "budget": {"max_cases": 1000, "per_case_timeout_ms": 250},
                    "case_stream_id": "linux-6.8-x86_64@sha256:1111:pcg32@1:b63232e7bd5d1a3c",
                    "corpus_revision": "linux-6.8-x86_64@sha256:1111",
                    "generator": {"name": "pcg32", "version": "1"},
                    "kernel_release": "6.8.0-lab",
                    "mutator_sequence": ["boundary_integer"],
                    "run_id": "ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
                    "schema_version": "1.0.0",
                    "scope": {"mode": "children"},
                    "seed": 1234,
                },
                "producer": "syscallfuzz.planner",
                "run_id": "ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
                "schema": "syscallfuzz.run_manifest",
                "schema_version": "1.0.0",
                "timestamp_unix_ns": 0,
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def test_orchestrate_dry_run_records_execution_without_finding(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)

    exit_code = main(
        [
            "--color",
            "never",
            "orchestrate",
            "--dry-run",
            "--manifest",
            str(manifest_path),
            "--artifact-base",
            str(tmp_path),
        ]
    )

    assert exit_code == EXIT_OK
    assert (tmp_path / "runs" / "test" / "execution_summaries.json").exists()
    assert not (tmp_path / "runs" / "test" / "findings.json").exists()


def test_orchestrate_without_dry_run_refuses_default_execution(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)

    exit_code = main(
        [
            "--color",
            "never",
            "orchestrate",
            "--manifest",
            str(manifest_path),
            "--artifact-base",
            str(tmp_path),
        ]
    )

    assert exit_code == EXIT_ERROR
    assert not (tmp_path / "runs").exists()


def test_single_run_orchestrator_emits_finding_for_timeout(tmp_path: Path) -> None:
    request = ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="runs/test",
        max_cases=1000,
        per_case_timeout_ms=250,
        dry_run=False,
    )
    artifact_root = tmp_path / "runs" / "test"
    result = SingleRunOrchestrator(executor=TimeoutExecutor(artifact_root)).run(request)
    findings = json.loads((artifact_root / "findings.json").read_text(encoding="utf-8"))
    finding = findings[0]

    assert result.should_stop is True
    assert result.finding_ref is not None
    assert finding["schema"] == "syscallfuzz.finding"
    assert finding["payload"]["kind"] == "timeout"


def test_orchestrate_returns_safety_stop_for_finding(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)
    orchestrator = SingleRunOrchestrator(executor=TimeoutExecutor(tmp_path / "runs" / "test"))

    exit_code = run_orchestrate(
        manifest_path=manifest_path,
        artifact_base=tmp_path,
        dry_run=False,
        color_mode=ColorMode.NEVER,
        orchestrator=orchestrator,
    )

    assert exit_code == EXIT_ERROR


def test_single_run_orchestrator_rejects_mismatched_run_id(tmp_path: Path) -> None:
    request = ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="runs/test",
        max_cases=1000,
        per_case_timeout_ms=250,
        dry_run=False,
    )

    with pytest.raises(OrchestrationError, match="run_id"):
        SingleRunOrchestrator(executor=WrongRunExecutor(tmp_path / "runs" / "test")).run(request)


def test_single_run_orchestrator_rejects_mismatched_artifact_root(tmp_path: Path) -> None:
    request = ExecutorRunRequest(
        run_id="ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
        artifact_root="runs/test",
        max_cases=1000,
        per_case_timeout_ms=250,
        dry_run=False,
    )

    with pytest.raises(OrchestrationError, match="artifact_root"):
        SingleRunOrchestrator(executor=WrongArtifactRootExecutor(tmp_path / "other")).run(request)
