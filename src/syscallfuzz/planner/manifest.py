from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast

from syscallfuzz.domain.models import (
    GeneratorSpec,
    MonitorScope,
    MonitorScopeMode,
    OutputEnvelope,
    RunBudget,
    RunManifest,
)

DEFAULT_GENERATOR = GeneratorSpec(name="pcg32", version="1")
DEFAULT_TIMESTAMP_UNIX_NS = 0
MANIFEST_SCHEMA = "syscallfuzz.run_manifest"
PRODUCER = "syscallfuzz.planner"
SCHEMA_VERSION = "1.0.0"


@dataclass(frozen=True)
class PlanConfig:
    seed: int
    kernel_release: str
    corpus_revision: str
    artifact_root: str
    budget: RunBudget
    scope: MonitorScope
    mutator_sequence: tuple[str, ...]
    generator: GeneratorSpec = DEFAULT_GENERATOR
    timestamp_unix_ns: int = DEFAULT_TIMESTAMP_UNIX_NS


def create_run_manifest_envelope(config: PlanConfig) -> OutputEnvelope:
    case_stream_id = compute_case_stream_id(config)
    run_id = compute_run_id(config=config, case_stream_id=case_stream_id)
    manifest = RunManifest(
        run_id=run_id,
        seed=config.seed,
        generator=config.generator,
        kernel_release=config.kernel_release,
        corpus_revision=config.corpus_revision,
        mutator_sequence=config.mutator_sequence,
        case_stream_id=case_stream_id,
        scope=config.scope,
        budget=config.budget,
        artifact_root=config.artifact_root,
    )
    return OutputEnvelope(
        schema=MANIFEST_SCHEMA,
        schema_version=SCHEMA_VERSION,
        producer=PRODUCER,
        run_id=run_id,
        timestamp_unix_ns=config.timestamp_unix_ns,
        payload=manifest.as_dict(),
    )


def compute_case_stream_id(config: PlanConfig) -> str:
    material = {
        "budget": config.budget.as_dict(),
        "corpus_revision": config.corpus_revision,
        "generator": config.generator.as_dict(),
        "mutator_sequence": list(config.mutator_sequence),
        "scope": config.scope.as_dict(),
        "seed": config.seed,
    }
    digest = hashlib.sha256(_canonical_json(material).encode("utf-8")).hexdigest()
    generator_id = f"{config.generator.name}@{config.generator.version}"
    return f"{config.corpus_revision}:{generator_id}:{digest[:16]}"


def compute_run_id(*, config: PlanConfig, case_stream_id: str) -> str:
    material = {
        "artifact_root": config.artifact_root,
        "case_stream_id": case_stream_id,
        "kernel_release": config.kernel_release,
        "timestamp_unix_ns": config.timestamp_unix_ns,
    }
    return str(uuid.uuid5(uuid.NAMESPACE_URL, _canonical_json(material)))


def plan_config_from_dict(raw_config: dict[str, object]) -> PlanConfig:
    seed = _required_int(raw_config, "seed")
    if seed < 0:
        raise ValueError("seed must be at least 0")
    kernel_release = _required_str(raw_config, "kernel_release")
    corpus_revision = _required_str(raw_config, "corpus_revision")
    artifact_root = _required_str(raw_config, "artifact_root")
    mutator_sequence = _required_str_tuple(raw_config, "mutator_sequence")
    if not mutator_sequence:
        raise ValueError("mutator_sequence must not be empty")

    budget = _budget_from_dict(_required_object(raw_config, "budget"))
    scope = _scope_from_dict(_required_object(raw_config, "scope"))
    generator = _generator_from_dict(raw_config.get("generator"))
    timestamp_unix_ns = _optional_int(raw_config, "timestamp_unix_ns", DEFAULT_TIMESTAMP_UNIX_NS)
    if timestamp_unix_ns < 0:
        raise ValueError("timestamp_unix_ns must be at least 0")

    return PlanConfig(
        seed=seed,
        kernel_release=kernel_release,
        corpus_revision=corpus_revision,
        artifact_root=artifact_root,
        budget=budget,
        scope=scope,
        mutator_sequence=mutator_sequence,
        generator=generator,
        timestamp_unix_ns=timestamp_unix_ns,
    )


def _budget_from_dict(raw_budget: dict[str, object]) -> RunBudget:
    max_cases = _required_int(raw_budget, "max_cases")
    per_case_timeout_ms = _required_int(raw_budget, "per_case_timeout_ms")
    if max_cases < 1:
        raise ValueError("budget.max_cases must be at least 1")
    if per_case_timeout_ms < 1:
        raise ValueError("budget.per_case_timeout_ms must be at least 1")
    return RunBudget(max_cases=max_cases, per_case_timeout_ms=per_case_timeout_ms)


def _scope_from_dict(raw_scope: dict[str, object]) -> MonitorScope:
    mode = MonitorScopeMode(_required_str(raw_scope, "mode"))
    cgroup_path = _optional_str(raw_scope, "cgroup_path")
    pid_allowlist = _optional_int_tuple(raw_scope, "pid_allowlist")
    return MonitorScope(mode=mode, cgroup_path=cgroup_path, pid_allowlist=pid_allowlist)


def _generator_from_dict(raw_generator: object) -> GeneratorSpec:
    if raw_generator is None:
        return DEFAULT_GENERATOR
    if not isinstance(raw_generator, dict):
        raise ValueError("generator must be an object")
    generator_payload = cast("dict[str, object]", raw_generator)
    return GeneratorSpec(
        name=_required_str(generator_payload, "name"),
        version=_required_str(generator_payload, "version"),
    )


def _canonical_json(payload: Mapping[str, object]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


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


def _optional_str(payload: dict[str, object], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _required_int(payload: dict[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer")
    return value


def _optional_int(payload: dict[str, object], key: str, default: int) -> int:
    value = payload.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer")
    return value


def _required_str_tuple(payload: dict[str, object], key: str) -> tuple[str, ...]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise ValueError(f"{key} must be an array")
    items = cast("list[object]", value)
    if not all(isinstance(item, str) and item for item in items):
        raise ValueError(f"{key} must contain only non-empty strings")
    return tuple(cast("list[str]", items))


def _optional_int_tuple(payload: dict[str, object], key: str) -> tuple[int, ...]:
    value = payload.get(key)
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError(f"{key} must be an array")
    items = cast("list[object]", value)
    if not all(not isinstance(item, bool) and isinstance(item, int) and item > 0 for item in items):
        raise ValueError(f"{key} must contain positive integers")
    return tuple(cast("list[int]", items))
