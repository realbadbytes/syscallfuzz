from __future__ import annotations

import json
from pathlib import Path

from syscallfuzz.cli import EXIT_ERROR, EXIT_OK, run_plan
from syscallfuzz.presentation import ColorMode


def test_plan_command_writes_manifest_envelope(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    output_path = tmp_path / "manifest.json"
    config_path.write_text(
        json.dumps(
            {
                "seed": 1234,
                "kernel_release": "6.8.0-lab",
                "corpus_revision": "linux-6.8-x86_64@sha256:1111",
                "artifact_root": "runs/test",
                "budget": {"max_cases": 1000, "per_case_timeout_ms": 250},
                "scope": {"mode": "children"},
                "mutator_sequence": ["boundary_integer", "flag_combination"],
            }
        ),
        encoding="utf-8",
    )

    exit_code = run_plan(
        config_path=config_path, output_path=output_path, color_mode=ColorMode.NEVER
    )
    envelope = json.loads(output_path.read_text(encoding="utf-8"))

    assert exit_code == EXIT_OK
    assert envelope["schema"] == "syscallfuzz.run_manifest"
    assert envelope["payload"]["seed"] == 1234
    assert envelope["payload"]["run_id"] == envelope["run_id"]
    assert output_path.read_text(encoding="utf-8") == (
        '{"payload": {"artifact_root": "runs/test", "budget": {"max_cases": 1000, '
        '"per_case_timeout_ms": 250}, "case_stream_id": '
        '"linux-6.8-x86_64@sha256:1111:pcg32@1:b63232e7bd5d1a3c", '
        '"corpus_revision": "linux-6.8-x86_64@sha256:1111", "generator": {"name": '
        '"pcg32", "version": "1"}, "kernel_release": "6.8.0-lab", '
        '"mutator_sequence": ["boundary_integer", "flag_combination"], "run_id": '
        '"ba8b5831-a17b-5041-a1ae-bbb5e4498a05", "schema_version": "1.0.0", '
        '"scope": {"mode": "children"}, "seed": 1234}, "producer": '
        '"syscallfuzz.planner", "run_id": "ba8b5831-a17b-5041-a1ae-bbb5e4498a05", '
        '"schema": "syscallfuzz.run_manifest", "schema_version": "1.0.0", '
        '"timestamp_unix_ns": 0}\n'
    )


def test_plan_command_rejects_invalid_config(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    output_path = tmp_path / "manifest.json"
    config_path.write_text("{}", encoding="utf-8")

    exit_code = run_plan(
        config_path=config_path, output_path=output_path, color_mode=ColorMode.NEVER
    )

    assert exit_code == EXIT_ERROR
    assert not output_path.exists()
