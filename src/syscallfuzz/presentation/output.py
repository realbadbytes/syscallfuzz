from __future__ import annotations

import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TextIO

from syscallfuzz.campaign import CampaignRunResult
from syscallfuzz.domain.models import DoctorReport, GeneratedCase, SyscallCorpus


class ColorMode(Enum):
    AUTO = "auto"
    ALWAYS = "always"
    NEVER = "never"


@dataclass(frozen=True)
class ConsoleRenderer:
    output: TextIO
    color_mode: ColorMode

    def error(self, message: str) -> None:
        self.output.write(f"{message}\n")

    def doctor(self, report: DoctorReport) -> None:
        self.output.write(f"{report.summary()}\n")
        use_color = _should_color(mode=self.color_mode, output=self.output)
        for check in report.checks:
            status = "ok" if check.supported else "missing"
            rendered_status = _paint_status(
                status=status, supported=check.supported, enabled=use_color
            )
            self.output.write(f"{rendered_status}: {check.name} - {check.detail}\n")

    def corpus(self, corpus: SyscallCorpus) -> None:
        self.output.write(
            f"SyscallFuzz corpus: {len(corpus.cases)} case(s), "
            f"abi={corpus.abi.value}, revision={corpus.corpus_revision}\n"
        )

    def case_stream(self, cases: Sequence[GeneratedCase]) -> None:
        first_case = cases[0].source_case_id if cases else "none"
        self.output.write(
            f"SyscallFuzz case stream: {len(cases)} case(s), first_source={first_case}\n"
        )

    def campaign(self, result: CampaignRunResult) -> None:
        mode = "dry-run" if result.summary.dry_run else "lab"
        finding = f", finding={result.finding_ref.path}" if result.finding_ref is not None else ""
        self.output.write(
            "SyscallFuzz campaign: "
            f"{result.summary.executed_cases}/{result.summary.planned_cases} {mode} case(s), "
            f"attempts={result.attempt_ref.path}, results={result.result_ref.path}, "
            f"summary={result.summary_ref.path}{finding}\n"
        )


@dataclass(frozen=True)
class JsonRenderer:
    output: TextIO

    def doctor(self, report: DoctorReport) -> None:
        self.output.write(json.dumps(report.as_dict(), sort_keys=True))
        self.output.write("\n")

    def corpus(self, corpus: SyscallCorpus) -> None:
        self.output.write(json.dumps(corpus.as_dict(), sort_keys=True))
        self.output.write("\n")

    def case_stream(self, cases: Sequence[GeneratedCase]) -> None:
        self.output.write(json.dumps([case.as_dict() for case in cases], sort_keys=True))
        self.output.write("\n")

    def campaign(self, result: CampaignRunResult) -> None:
        self.output.write(json.dumps(result.as_dict(), sort_keys=True))
        self.output.write("\n")


def _should_color(*, mode: ColorMode, output: TextIO) -> bool:
    if mode is ColorMode.NEVER:
        return False
    if mode is ColorMode.ALWAYS:
        return True
    if os.environ.get("NO_COLOR") is not None:
        return False
    if os.environ.get("FORCE_COLOR") is not None:
        return True
    return output.isatty()


def _paint_status(*, status: str, supported: bool, enabled: bool) -> str:
    if not enabled:
        return status
    color = "32" if supported else "31"
    return f"\033[{color}m{status}\033[0m"


def stdout_console_renderer(color_mode: ColorMode) -> ConsoleRenderer:
    return ConsoleRenderer(output=sys.stdout, color_mode=color_mode)


def stderr_console_renderer(color_mode: ColorMode) -> ConsoleRenderer:
    return ConsoleRenderer(output=sys.stderr, color_mode=color_mode)


def stdout_json_renderer() -> JsonRenderer:
    return JsonRenderer(output=sys.stdout)
