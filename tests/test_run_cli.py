from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from syscallfuzz.cli import EXIT_ERROR, EXIT_OK, run_manifest
from syscallfuzz.domain.models import ExecutorRunRequest, ExecutorRunResult
from syscallfuzz.presentation import ColorMode


@dataclass
class RecordingExecutor:
    request: ExecutorRunRequest | None = None

    def run(self, request: ExecutorRunRequest) -> ExecutorRunResult:
        self.request = request
        return ExecutorRunResult(
            run_id=request.run_id,
            artifact_root=request.artifact_root,
            dry_run=request.dry_run,
            planned_cases=request.max_cases,
            per_case_timeout_ms=request.per_case_timeout_ms,
            executed_cases=0,
            timed_out_cases=0,
            summary_path="summary.json",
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
                    "mutator_sequence": ["boundary_integer", "flag_combination"],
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


def test_run_manifest_dry_run_creates_artifact_summary(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)

    exit_code = run_manifest(
        manifest_path=manifest_path,
        artifact_base=tmp_path,
        dry_run=True,
        color_mode=ColorMode.NEVER,
    )
    summary_path = tmp_path / "runs" / "test" / "execution_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    assert exit_code == EXIT_OK
    assert summary["dry_run"] is True
    assert summary["executed_cases"] == 0


def test_run_manifest_accepts_executor_port(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)
    executor = RecordingExecutor()

    exit_code = run_manifest(
        manifest_path=manifest_path,
        artifact_base=tmp_path,
        dry_run=True,
        color_mode=ColorMode.NEVER,
        executor=executor,
    )

    assert exit_code == EXIT_OK
    assert executor.request is not None
    assert executor.request.artifact_root == "runs/test"


def test_run_manifest_without_dry_run_refuses_execution(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)

    exit_code = run_manifest(
        manifest_path=manifest_path,
        artifact_base=tmp_path,
        dry_run=False,
        color_mode=ColorMode.NEVER,
    )

    assert exit_code == EXIT_ERROR
    assert not (tmp_path / "runs").exists()


def test_run_manifest_rejects_wrong_schema(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)
    envelope = json.loads(manifest_path.read_text(encoding="utf-8"))
    envelope["schema"] = "syscallfuzz.monitor_event"
    manifest_path.write_text(json.dumps(envelope) + "\n", encoding="utf-8")

    exit_code = run_manifest(
        manifest_path=manifest_path,
        artifact_base=tmp_path,
        dry_run=True,
        color_mode=ColorMode.NEVER,
    )

    assert exit_code == EXIT_ERROR
    assert not (tmp_path / "runs").exists()
