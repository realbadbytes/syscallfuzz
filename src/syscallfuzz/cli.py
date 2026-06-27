from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from syscallfuzz import __version__
from syscallfuzz.campaign import CampaignError, run_dry_run_campaign, run_lab_campaign
from syscallfuzz.corpus import CorpusLoadError, load_corpus
from syscallfuzz.domain.executor import Executor
from syscallfuzz.domain.invocation import NativeSyscallInvoker
from syscallfuzz.domain.models import (
    GeneratorSpec,
    MonitorScope,
    MonitorScopeMode,
    OutputEnvelope,
    RunBudget,
    RunManifest,
    SyscallAbi,
)
from syscallfuzz.domain.monitor import MonitorLoader
from syscallfuzz.executor import (
    DryRunExecutor,
    ExecutorError,
    SupervisedExecutor,
    request_from_manifest_payload,
)
from syscallfuzz.generator import CaseGeneratorError, generate_case_stream
from syscallfuzz.invocation import LinuxNativeSyscallInvoker
from syscallfuzz.monitor import DryRunMonitorLoader, MonitorLoadError, request_from_manifest
from syscallfuzz.monitor.doctor import DoctorProbe, check_environment
from syscallfuzz.orchestration import OrchestrationError, SingleRunOrchestrator
from syscallfuzz.planner.manifest import create_run_manifest_envelope, plan_config_from_dict
from syscallfuzz.presentation import ColorMode
from syscallfuzz.presentation.output import (
    stderr_console_renderer,
    stdout_console_renderer,
    stdout_json_renderer,
)
from syscallfuzz.storage import (
    JsonIoError,
    read_envelope_json,
    read_json_object,
    write_envelope_json,
)
from syscallfuzz.storage.schemas import SchemaLoadError, validate_run_manifest_envelope

EXIT_OK = 0
EXIT_ERROR = 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="syscallfuzz")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--color", choices=[mode.value for mode in ColorMode], default=ColorMode.AUTO.value
    )

    subcommands = parser.add_subparsers(dest="command", required=True)
    doctor = subcommands.add_parser("doctor", help="report Linux/BPF feature support")
    doctor.add_argument("--json", action="store_true", dest="json_output")
    plan = subcommands.add_parser("plan", help="validate config and write a run manifest")
    plan.add_argument("--config", required=True, type=Path)
    plan.add_argument("--out", required=True, type=Path)
    corpus = subcommands.add_parser("corpus", help="inspect syscall corpus data")
    corpus_subcommands = corpus.add_subparsers(dest="corpus_command", required=True)
    corpus_inspect = corpus_subcommands.add_parser(
        "inspect", help="validate and summarize a corpus"
    )
    corpus_inspect.add_argument("--path", required=True, type=Path)
    corpus_inspect.add_argument(
        "--abi", choices=[abi.value for abi in SyscallAbi], default=SyscallAbi.LINUX_X86_64.value
    )
    corpus_inspect.add_argument("--json", action="store_true", dest="json_output")
    corpus_stream = corpus_subcommands.add_parser(
        "stream", help="emit a deterministic case stream from a corpus"
    )
    corpus_stream.add_argument("--path", required=True, type=Path)
    corpus_stream.add_argument(
        "--abi", choices=[abi.value for abi in SyscallAbi], default=SyscallAbi.LINUX_X86_64.value
    )
    corpus_stream.add_argument("--seed", required=True, type=int)
    corpus_stream.add_argument("--max-cases", required=True, type=int)
    corpus_stream.add_argument("--mutator", action="append", dest="mutator_sequence", default=[])
    corpus_stream.add_argument("--json", action="store_true", dest="json_output")
    campaign = subcommands.add_parser("campaign", help="run a bounded campaign workflow")
    campaign_subcommands = campaign.add_subparsers(dest="campaign_command", required=True)
    campaign_run = campaign_subcommands.add_parser(
        "run", help="run a bounded campaign over a corpus"
    )
    campaign_run.add_argument("--corpus", required=True, type=Path)
    campaign_run.add_argument("--artifact-base", required=True, type=Path)
    campaign_run.add_argument("--artifact-root", required=True)
    campaign_run.add_argument("--run-id", required=True)
    campaign_run.add_argument(
        "--abi", choices=[abi.value for abi in SyscallAbi], default=SyscallAbi.LINUX_X86_64.value
    )
    campaign_run.add_argument("--seed", required=True, type=int)
    campaign_run.add_argument("--max-cases", required=True, type=int)
    campaign_run.add_argument("--timeout-ms", required=True, type=int)
    campaign_run.add_argument("--mutator", action="append", dest="mutator_sequence", default=[])
    campaign_run.add_argument("--execute-lab", action="store_true")
    campaign_run.add_argument("--json", action="store_true", dest="json_output")
    run = subcommands.add_parser("run", help="execute a planned run")
    run.add_argument("--manifest", required=True, type=Path)
    run.add_argument("--artifact-base", type=Path)
    run.add_argument("--dry-run", action="store_true")
    orchestrate = subcommands.add_parser("orchestrate", help="run one manifest through safe seams")
    orchestrate.add_argument("--manifest", required=True, type=Path)
    orchestrate.add_argument("--artifact-base", type=Path)
    orchestrate.add_argument("--dry-run", action="store_true")
    monitor = subcommands.add_parser("monitor", help="manage the eBPF monitor boundary")
    monitor_subcommands = monitor.add_subparsers(dest="monitor_command", required=True)
    monitor_load = monitor_subcommands.add_parser("load", help="prepare monitor loading")
    monitor_load.add_argument("--manifest", required=True, type=Path)
    monitor_load.add_argument("--dry-run", action="store_true")
    monitor_load.add_argument("--allow-broad-scope", action="store_true")
    monitor_unload = monitor_subcommands.add_parser("unload", help="prepare monitor unloading")
    monitor_unload.add_argument("--run-id", required=True)
    monitor_unload.add_argument("--dry-run", action="store_true")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "doctor":
        color_mode = ColorMode(str(args.color))
        return run_doctor(
            json_output=bool(args.json_output), color_mode=color_mode, probe=DoctorProbe()
        )
    if args.command == "plan":
        color_mode = ColorMode(str(args.color))
        return run_plan(config_path=args.config, output_path=args.out, color_mode=color_mode)
    if args.command == "corpus":
        color_mode = ColorMode(str(args.color))
        if args.corpus_command == "inspect":
            return run_corpus_inspect(
                corpus_path=args.path,
                expected_abi=SyscallAbi(str(args.abi)),
                json_output=bool(args.json_output),
                color_mode=color_mode,
            )
        if args.corpus_command == "stream":
            return run_corpus_stream(
                corpus_path=args.path,
                expected_abi=SyscallAbi(str(args.abi)),
                seed=int(args.seed),
                max_cases=int(args.max_cases),
                mutator_sequence=tuple(cast("list[str]", args.mutator_sequence)),
                json_output=bool(args.json_output),
                color_mode=color_mode,
            )
    if args.command == "campaign":
        color_mode = ColorMode(str(args.color))
        if args.campaign_command == "run":
            return run_campaign(
                corpus_path=args.corpus,
                artifact_base=args.artifact_base,
                artifact_root=str(args.artifact_root),
                run_id=str(args.run_id),
                expected_abi=SyscallAbi(str(args.abi)),
                seed=int(args.seed),
                max_cases=int(args.max_cases),
                timeout_ms=int(args.timeout_ms),
                mutator_sequence=tuple(cast("list[str]", args.mutator_sequence)),
                execute_lab=bool(args.execute_lab),
                json_output=bool(args.json_output),
                color_mode=color_mode,
            )
    if args.command == "run":
        color_mode = ColorMode(str(args.color))
        return run_manifest(
            manifest_path=args.manifest,
            artifact_base=args.artifact_base,
            dry_run=bool(args.dry_run),
            color_mode=color_mode,
        )
    if args.command == "orchestrate":
        color_mode = ColorMode(str(args.color))
        return run_orchestrate(
            manifest_path=args.manifest,
            artifact_base=args.artifact_base,
            dry_run=bool(args.dry_run),
            color_mode=color_mode,
        )
    if args.command == "monitor":
        color_mode = ColorMode(str(args.color))
        if args.monitor_command == "load":
            return run_monitor_load(
                manifest_path=args.manifest,
                dry_run=bool(args.dry_run),
                allow_broad_scope=bool(args.allow_broad_scope),
                color_mode=color_mode,
            )
        if args.monitor_command == "unload":
            return run_monitor_unload(
                run_id=str(args.run_id), dry_run=bool(args.dry_run), color_mode=color_mode
            )
    raise AssertionError(f"unhandled command {args.command!r}")


def run_doctor(*, json_output: bool, color_mode: ColorMode, probe: DoctorProbe) -> int:
    report = check_environment(probe)
    if json_output:
        stdout_json_renderer().doctor(report)
    else:
        stdout_console_renderer(color_mode).doctor(report)
    return EXIT_OK if report.is_supported else EXIT_ERROR


def run_plan(*, config_path: Path, output_path: Path, color_mode: ColorMode) -> int:
    try:
        config = plan_config_from_dict(read_json_object(config_path))
        envelope = create_run_manifest_envelope(config)
        validate_run_manifest_envelope(envelope)
        write_envelope_json(output_path, envelope)
    except (JsonIoError, SchemaLoadError, ValueError) as exc:
        stderr_console_renderer(color_mode).error(f"plan failed: {exc}")
        return EXIT_ERROR
    return EXIT_OK


def run_corpus_inspect(
    *,
    corpus_path: Path,
    expected_abi: SyscallAbi,
    json_output: bool,
    color_mode: ColorMode,
) -> int:
    try:
        corpus = load_corpus(corpus_path, expected_abi=expected_abi)
    except CorpusLoadError as exc:
        stderr_console_renderer(color_mode).error(f"corpus inspect failed: {exc}")
        return EXIT_ERROR
    if json_output:
        stdout_json_renderer().corpus(corpus)
    else:
        stdout_console_renderer(color_mode).corpus(corpus)
    return EXIT_OK


def run_corpus_stream(
    *,
    corpus_path: Path,
    expected_abi: SyscallAbi,
    seed: int,
    max_cases: int,
    mutator_sequence: tuple[str, ...],
    json_output: bool,
    color_mode: ColorMode,
) -> int:
    try:
        corpus = load_corpus(corpus_path, expected_abi=expected_abi)
        generated_cases = generate_case_stream(
            corpus=corpus,
            seed=seed,
            mutator_sequence=mutator_sequence,
            max_cases=max_cases,
        )
    except (CaseGeneratorError, CorpusLoadError) as exc:
        stderr_console_renderer(color_mode).error(f"corpus stream failed: {exc}")
        return EXIT_ERROR
    if json_output:
        stdout_json_renderer().case_stream(generated_cases)
    else:
        stdout_console_renderer(color_mode).case_stream(generated_cases)
    return EXIT_OK


def run_campaign(
    *,
    corpus_path: Path,
    artifact_base: Path,
    artifact_root: str,
    run_id: str,
    expected_abi: SyscallAbi,
    seed: int,
    max_cases: int,
    timeout_ms: int,
    mutator_sequence: tuple[str, ...],
    execute_lab: bool,
    json_output: bool,
    color_mode: ColorMode,
    live_helper: NativeSyscallInvoker | None = None,
) -> int:
    try:
        corpus = load_corpus(corpus_path, expected_abi=expected_abi)
        if execute_lab:
            result = run_lab_campaign(
                corpus=corpus,
                artifact_base=artifact_base,
                artifact_root=artifact_root,
                run_id=run_id,
                seed=seed,
                mutator_sequence=mutator_sequence,
                max_cases=max_cases,
                abi=expected_abi,
                timeout_ms=timeout_ms,
                helper=live_helper if live_helper is not None else LinuxNativeSyscallInvoker(),
            )
        else:
            result = run_dry_run_campaign(
                corpus=corpus,
                artifact_base=artifact_base,
                artifact_root=artifact_root,
                run_id=run_id,
                seed=seed,
                mutator_sequence=mutator_sequence,
                max_cases=max_cases,
                abi=expected_abi,
                timeout_ms=timeout_ms,
            )
    except (CampaignError, CorpusLoadError) as exc:
        stderr_console_renderer(color_mode).error(f"campaign failed: {exc}")
        return EXIT_ERROR
    if json_output:
        stdout_json_renderer().campaign(result)
    else:
        stdout_console_renderer(color_mode).campaign(result)
    if result.should_stop:
        return EXIT_ERROR
    if result.finding_ref is not None:
        return EXIT_ERROR
    return EXIT_OK


def run_monitor_load(
    *,
    manifest_path: Path,
    dry_run: bool,
    allow_broad_scope: bool,
    color_mode: ColorMode,
    loader: MonitorLoader | None = None,
) -> int:
    try:
        envelope = _run_manifest_envelope_from_dict(read_envelope_json(manifest_path))
        validate_run_manifest_envelope(envelope)
        manifest = _run_manifest_from_payload(envelope.payload)
        request = request_from_manifest(
            manifest,
            dry_run=dry_run,
            allow_broad_scope=allow_broad_scope,
        )
        selected_loader = loader if loader is not None else DryRunMonitorLoader()
        selected_loader.load(request)
    except (ExecutorError, JsonIoError, MonitorLoadError, SchemaLoadError, ValueError) as exc:
        stderr_console_renderer(color_mode).error(f"monitor load failed: {exc}")
        return EXIT_ERROR
    return EXIT_OK


def run_monitor_unload(
    *, run_id: str, dry_run: bool, color_mode: ColorMode, loader: MonitorLoader | None = None
) -> int:
    try:
        selected_loader = loader if loader is not None else DryRunMonitorLoader()
        selected_loader.unload(run_id, dry_run=dry_run)
    except MonitorLoadError as exc:
        stderr_console_renderer(color_mode).error(f"monitor unload failed: {exc}")
        return EXIT_ERROR
    return EXIT_OK


def run_manifest(
    *,
    manifest_path: Path,
    artifact_base: Path | None,
    dry_run: bool,
    color_mode: ColorMode,
    executor: Executor | None = None,
) -> int:
    if not dry_run and executor is None:
        stderr_console_renderer(color_mode).error(
            "run failed: non-dry-run manifest execution is not implemented; "
            "use campaign run --execute-lab"
        )
        return EXIT_ERROR
    try:
        envelope = _run_manifest_envelope_from_dict(read_envelope_json(manifest_path))
        validate_run_manifest_envelope(envelope)
        request = request_from_manifest_payload(envelope.payload, dry_run=dry_run)
        selected_executor = executor
        if selected_executor is None:
            selected_executor = (
                DryRunExecutor(artifact_base=artifact_base)
                if dry_run
                else SupervisedExecutor(artifact_base=artifact_base)
            )
        selected_executor.run(request)
    except (ExecutorError, JsonIoError, SchemaLoadError) as exc:
        stderr_console_renderer(color_mode).error(f"run failed: {exc}")
        return EXIT_ERROR
    return EXIT_OK


def run_orchestrate(
    *,
    manifest_path: Path,
    artifact_base: Path | None,
    dry_run: bool,
    color_mode: ColorMode,
    orchestrator: SingleRunOrchestrator | None = None,
) -> int:
    if not dry_run and orchestrator is None:
        stderr_console_renderer(color_mode).error(
            "orchestrate failed: non-dry-run manifest execution is not implemented; "
            "use campaign run --execute-lab"
        )
        return EXIT_ERROR
    try:
        envelope = _run_manifest_envelope_from_dict(read_envelope_json(manifest_path))
        validate_run_manifest_envelope(envelope)
        request = request_from_manifest_payload(envelope.payload, dry_run=dry_run)
        selected_orchestrator = orchestrator
        if selected_orchestrator is None:
            executor = (
                DryRunExecutor(artifact_base=artifact_base)
                if dry_run
                else SupervisedExecutor(artifact_base=artifact_base)
            )
            selected_orchestrator = SingleRunOrchestrator(executor=executor)
        result = selected_orchestrator.run(request)
    except (ExecutorError, JsonIoError, OrchestrationError, SchemaLoadError, ValueError) as exc:
        stderr_console_renderer(color_mode).error(f"orchestrate failed: {exc}")
        return EXIT_ERROR
    if result.should_stop:
        return EXIT_ERROR
    if result.finding_ref is not None:
        return EXIT_ERROR
    return EXIT_OK


def _run_manifest_envelope_from_dict(envelope: dict[str, object]) -> OutputEnvelope:
    schema = envelope.get("schema")
    schema_version = envelope.get("schema_version")
    producer = envelope.get("producer")
    run_id = envelope.get("run_id")
    timestamp_unix_ns = envelope.get("timestamp_unix_ns")
    payload = envelope.get("payload")

    if not isinstance(schema, str) or schema != "syscallfuzz.run_manifest":
        raise ExecutorError("manifest envelope has unexpected schema")
    if not isinstance(schema_version, str) or not schema_version:
        raise ExecutorError("manifest envelope missing schema_version")
    if not isinstance(producer, str) or not producer:
        raise ExecutorError("manifest envelope missing producer")
    if not isinstance(run_id, str) or not run_id:
        raise ExecutorError("manifest envelope missing run_id")
    if (
        isinstance(timestamp_unix_ns, bool)
        or not isinstance(timestamp_unix_ns, int)
        or timestamp_unix_ns < 0
    ):
        raise ExecutorError("manifest envelope has invalid timestamp_unix_ns")
    if not isinstance(payload, dict):
        raise ExecutorError("manifest envelope missing payload object")

    return OutputEnvelope(
        schema=schema,
        schema_version=schema_version,
        producer=producer,
        run_id=run_id,
        timestamp_unix_ns=timestamp_unix_ns,
        payload=cast("dict[str, object]", payload),
    )


def _run_manifest_from_payload(payload: dict[str, object]) -> RunManifest:
    generator_payload = _required_object(payload, "generator")
    budget_payload = _required_object(payload, "budget")
    return RunManifest(
        run_id=_required_str(payload, "run_id"),
        seed=_required_int(payload, "seed"),
        generator=GeneratorSpec(
            name=_required_str(generator_payload, "name"),
            version=_required_str(generator_payload, "version"),
        ),
        kernel_release=_required_str(payload, "kernel_release"),
        corpus_revision=_required_str(payload, "corpus_revision"),
        mutator_sequence=_required_str_tuple(payload, "mutator_sequence"),
        case_stream_id=_required_str(payload, "case_stream_id"),
        scope=_monitor_scope_from_payload(_required_object(payload, "scope")),
        budget=RunBudget(
            max_cases=_required_int(budget_payload, "max_cases"),
            per_case_timeout_ms=_required_int(budget_payload, "per_case_timeout_ms"),
        ),
        artifact_root=_required_str(payload, "artifact_root"),
    )


def _monitor_scope_from_payload(payload: dict[str, object]) -> MonitorScope:
    mode = MonitorScopeMode(_required_str(payload, "mode"))
    cgroup_path = payload.get("cgroup_path")
    pid_allowlist = payload.get("pid_allowlist")
    if cgroup_path is not None and not isinstance(cgroup_path, str):
        raise ValueError("scope.cgroup_path must be a string")
    if pid_allowlist is None:
        pid_values: tuple[int, ...] = ()
    elif isinstance(pid_allowlist, list):
        raw_pid_values = cast("list[object]", pid_allowlist)
        if not all(isinstance(pid, int) and not isinstance(pid, bool) for pid in raw_pid_values):
            raise ValueError("scope.pid_allowlist must be an integer array")
        pid_values = tuple(cast("list[int]", raw_pid_values))
    else:
        raise ValueError("scope.pid_allowlist must be an integer array")
    return MonitorScope(mode=mode, cgroup_path=cgroup_path, pid_allowlist=pid_values)


def _required_object(payload: dict[str, object], key: str) -> dict[str, object]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be an object")
    return cast("dict[str, object]", value)


def _required_str(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _required_int(payload: dict[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer")
    return value


def _required_str_tuple(payload: dict[str, object], key: str) -> tuple[str, ...]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise ValueError(f"{key} must be a string array")
    items = cast("list[object]", value)
    if not all(isinstance(item, str) for item in items):
        raise ValueError(f"{key} must be a string array")
    return tuple(cast("list[str]", items))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
