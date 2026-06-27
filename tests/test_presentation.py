from __future__ import annotations

from io import StringIO

from syscallfuzz.campaign import CampaignRunResult
from syscallfuzz.domain.models import ArtifactRef, DoctorCheck, DoctorReport, ExecutorRunResult
from syscallfuzz.presentation import ColorMode, ConsoleRenderer, JsonRenderer


def test_console_renderer_color_never_is_plain() -> None:
    output = StringIO()
    report = DoctorReport(checks=(DoctorCheck(name="linux", supported=True, detail="kernel test"),))

    ConsoleRenderer(output=output, color_mode=ColorMode.NEVER).doctor(report)

    assert "\033[" not in output.getvalue()
    assert "ok: linux - kernel test" in output.getvalue()


def test_console_renderer_color_always_marks_status() -> None:
    output = StringIO()
    report = DoctorReport(
        checks=(DoctorCheck(name="linux", supported=False, detail="found Darwin"),)
    )

    ConsoleRenderer(output=output, color_mode=ColorMode.ALWAYS).doctor(report)

    assert "\033[31mmissing\033[0m: linux - found Darwin" in output.getvalue()


def test_json_renderer_emits_report_object() -> None:
    output = StringIO()
    report = DoctorReport(checks=(DoctorCheck(name="linux", supported=True, detail="kernel test"),))

    JsonRenderer(output=output).doctor(report)

    assert output.getvalue().startswith('{"checks":')


def test_console_renderer_labels_lab_campaign() -> None:
    output = StringIO()
    result = CampaignRunResult(
        summary=ExecutorRunResult(
            run_id="run",
            artifact_root="/tmp/run",
            dry_run=False,
            planned_cases=1,
            per_case_timeout_ms=250,
            executed_cases=1,
            timed_out_cases=0,
            summary_path="/tmp/run/execution_summaries.json",
        ),
        attempt_ref=ArtifactRef(path="generated_case_attempts.json", sha256="2" * 64),
        summary_ref=ArtifactRef(path="execution_summaries.json", sha256="0" * 64),
        result_ref=ArtifactRef(path="generated_invocation_results.json", sha256="1" * 64),
    )

    ConsoleRenderer(output=output, color_mode=ColorMode.NEVER).campaign(result)

    assert "1/1 lab case(s)" in output.getvalue()
    assert "attempts=generated_case_attempts.json" in output.getvalue()
