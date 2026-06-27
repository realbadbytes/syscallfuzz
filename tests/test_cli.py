from __future__ import annotations

import json
from pathlib import Path

from pytest import CaptureFixture

from syscallfuzz.cli import EXIT_ERROR, EXIT_OK, build_parser, run_doctor
from syscallfuzz.monitor.doctor import DoctorProbe
from syscallfuzz.presentation import ColorMode


class SupportedProbe(DoctorProbe):
    def system_name(self) -> str:
        return "Linux"

    def kernel_release(self) -> str:
        return "6.8.0-test"

    def path_exists(self, path: Path) -> bool:
        return True

    def read_text(self, path: Path) -> str | None:
        return "1"


class UnsupportedProbe(DoctorProbe):
    def system_name(self) -> str:
        return "Darwin"

    def kernel_release(self) -> str:
        return "23.0.0"

    def path_exists(self, path: Path) -> bool:
        return False

    def read_text(self, path: Path) -> str | None:
        return None


def test_parser_wires_doctor_command() -> None:
    args = build_parser().parse_args(["--color", "never", "doctor", "--json"])
    assert args.color == "never"
    assert args.command == "doctor"
    assert args.json_output is True


def test_parser_wires_current_command_surface() -> None:
    parser = build_parser()

    plan = parser.parse_args(["plan", "--config", "config.json", "--out", "manifest.json"])
    corpus = parser.parse_args(["corpus", "inspect", "--path", "corpus.json"])
    corpus_stream = parser.parse_args(
        [
            "corpus",
            "stream",
            "--path",
            "corpus.json",
            "--seed",
            "1234",
            "--max-cases",
            "2",
            "--mutator",
            "boundary_integer",
        ]
    )
    campaign = parser.parse_args(
        [
            "campaign",
            "run",
            "--corpus",
            "corpus.json",
            "--artifact-base",
            "artifacts",
            "--artifact-root",
            "runs/campaign",
            "--run-id",
            "campaign-1",
            "--seed",
            "1234",
            "--max-cases",
            "2",
            "--timeout-ms",
            "250",
            "--mutator",
            "boundary_integer",
        ]
    )
    run = parser.parse_args(["run", "--manifest", "manifest.json", "--dry-run"])
    orchestrate = parser.parse_args(["orchestrate", "--manifest", "manifest.json", "--dry-run"])
    monitor_load = parser.parse_args(
        ["monitor", "load", "--manifest", "manifest.json", "--dry-run"]
    )
    monitor_unload = parser.parse_args(["monitor", "unload", "--run-id", "run"])

    assert plan.command == "plan"
    assert corpus.command == "corpus"
    assert corpus.corpus_command == "inspect"
    assert corpus_stream.command == "corpus"
    assert corpus_stream.corpus_command == "stream"
    assert campaign.command == "campaign"
    assert campaign.campaign_command == "run"
    assert run.command == "run"
    assert orchestrate.command == "orchestrate"
    assert monitor_load.command == "monitor"
    assert monitor_load.monitor_command == "load"
    assert monitor_unload.command == "monitor"
    assert monitor_unload.monitor_command == "unload"


def test_doctor_json_supported(capsys: CaptureFixture[str]) -> None:
    exit_code = run_doctor(json_output=True, color_mode=ColorMode.NEVER, probe=SupportedProbe())
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == EXIT_OK
    assert payload["supported"] is True
    assert {check["name"] for check in payload["checks"]} == {
        "linux",
        "bpffs",
        "kernel BTF",
        "unprivileged BPF policy",
    }


def test_doctor_reports_unsupported(capsys: CaptureFixture[str]) -> None:
    exit_code = run_doctor(json_output=False, color_mode=ColorMode.NEVER, probe=UnsupportedProbe())
    captured = capsys.readouterr()

    assert exit_code == EXIT_ERROR
    assert "unsupported" in captured.out
