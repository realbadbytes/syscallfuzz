from __future__ import annotations

import json
from pathlib import Path

from syscallfuzz.cli import EXIT_ERROR, EXIT_OK, main


def _write_manifest(path: Path, *, scope: dict[str, object] | None = None) -> None:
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
                    "scope": scope or {"mode": "children"},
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


def test_monitor_load_dry_run_accepts_child_scope(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)

    assert (
        main(["--color", "never", "monitor", "load", "--dry-run", "--manifest", str(manifest_path)])
        == EXIT_OK
    )


def test_monitor_load_refuses_real_load(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)

    assert (
        main(["--color", "never", "monitor", "load", "--manifest", str(manifest_path)])
        == EXIT_ERROR
    )


def test_monitor_load_requires_broad_scope_flag(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path, scope={"mode": "cgroup", "cgroup_path": "/sys/fs/cgroup/lab"})

    assert (
        main(["--color", "never", "monitor", "load", "--dry-run", "--manifest", str(manifest_path)])
        == EXIT_ERROR
    )


def test_monitor_load_rejects_wrong_envelope_schema(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path)
    envelope = json.loads(manifest_path.read_text(encoding="utf-8"))
    envelope["schema"] = "syscallfuzz.monitor_event"
    manifest_path.write_text(json.dumps(envelope) + "\n", encoding="utf-8")

    assert (
        main(["--color", "never", "monitor", "load", "--dry-run", "--manifest", str(manifest_path)])
        == EXIT_ERROR
    )


def test_monitor_unload_dry_run_accepts_run_id() -> None:
    assert (
        main(
            [
                "--color",
                "never",
                "monitor",
                "unload",
                "--dry-run",
                "--run-id",
                "ba8b5831-a17b-5041-a1ae-bbb5e4498a05",
            ]
        )
        == EXIT_OK
    )
