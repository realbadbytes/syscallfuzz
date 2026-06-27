from __future__ import annotations

from syscallfuzz.domain.models import MonitorScope, MonitorScopeMode, OutputEnvelope, RunBudget
from syscallfuzz.planner.manifest import (
    DEFAULT_GENERATOR,
    PlanConfig,
    create_run_manifest_envelope,
    plan_config_from_dict,
)
from syscallfuzz.storage.schemas import SchemaLoadError, validate_run_manifest_envelope


def test_manifest_envelope_is_deterministic() -> None:
    config = PlanConfig(
        seed=1234,
        kernel_release="6.8.0-lab",
        corpus_revision="linux-6.8-x86_64@sha256:1111",
        artifact_root="runs/test",
        budget=RunBudget(max_cases=1000, per_case_timeout_ms=250),
        scope=MonitorScope(mode=MonitorScopeMode.CHILDREN),
        mutator_sequence=("boundary_integer", "flag_combination"),
        generator=DEFAULT_GENERATOR,
        timestamp_unix_ns=0,
    )

    first = create_run_manifest_envelope(config)
    second = create_run_manifest_envelope(config)

    assert first.as_dict() == second.as_dict()
    assert first.schema == "syscallfuzz.run_manifest"
    assert first.payload["run_id"] == first.run_id
    assert first.payload["case_stream_id"] == (
        "linux-6.8-x86_64@sha256:1111:pcg32@1:b63232e7bd5d1a3c"
    )


def test_manifest_envelope_satisfies_required_schema_fields() -> None:
    config = plan_config_from_dict(
        {
            "seed": 1234,
            "kernel_release": "6.8.0-lab",
            "corpus_revision": "linux-6.8-x86_64@sha256:1111",
            "artifact_root": "runs/test",
            "budget": {"max_cases": 1000, "per_case_timeout_ms": 250},
            "scope": {"mode": "children"},
            "mutator_sequence": ["boundary_integer", "flag_combination"],
        }
    )
    envelope = create_run_manifest_envelope(config)

    validate_run_manifest_envelope(envelope)


def test_config_rejects_empty_mutator_sequence() -> None:
    try:
        plan_config_from_dict(
            {
                "seed": 1234,
                "kernel_release": "6.8.0-lab",
                "corpus_revision": "linux-6.8-x86_64@sha256:1111",
                "artifact_root": "runs/test",
                "budget": {"max_cases": 1000, "per_case_timeout_ms": 250},
                "scope": {"mode": "children"},
                "mutator_sequence": [],
            }
        )
    except ValueError as exc:
        assert "mutator_sequence" in str(exc)
    else:
        raise AssertionError("empty mutator_sequence should fail")


def test_config_rejects_bool_and_negative_integers() -> None:
    for key, value in (("seed", True), ("seed", -1), ("timestamp_unix_ns", -1)):
        config: dict[str, object] = {
            "seed": 1234,
            "kernel_release": "6.8.0-lab",
            "corpus_revision": "linux-6.8-x86_64@sha256:1111",
            "artifact_root": "runs/test",
            "budget": {"max_cases": 1000, "per_case_timeout_ms": 250},
            "scope": {"mode": "children"},
            "mutator_sequence": ["boundary_integer", "flag_combination"],
        }
        config[key] = value

        try:
            plan_config_from_dict(config)
        except ValueError:
            continue
        raise AssertionError(f"{key}={value!r} should fail")


def test_validator_rejects_wrong_version_and_extra_fields() -> None:
    config = plan_config_from_dict(
        {
            "seed": 1234,
            "kernel_release": "6.8.0-lab",
            "corpus_revision": "linux-6.8-x86_64@sha256:1111",
            "artifact_root": "runs/test",
            "budget": {"max_cases": 1000, "per_case_timeout_ms": 250},
            "scope": {"mode": "children"},
            "mutator_sequence": ["boundary_integer", "flag_combination"],
        }
    )
    envelope = create_run_manifest_envelope(config)
    envelope.payload["schema_version"] = "2.0.0"

    try:
        validate_run_manifest_envelope(envelope)
    except SchemaLoadError as exc:
        assert "schema_version" in str(exc)
    else:
        raise AssertionError("wrong schema version should fail")

    envelope = create_run_manifest_envelope(config)
    envelope.payload["extra"] = "bad"

    try:
        validate_run_manifest_envelope(envelope)
    except SchemaLoadError as exc:
        assert "extra" in str(exc)
    else:
        raise AssertionError("extra payload field should fail")


def test_validator_rejects_bad_uuid_empty_string_and_empty_array() -> None:
    config = plan_config_from_dict(
        {
            "seed": 1234,
            "kernel_release": "6.8.0-lab",
            "corpus_revision": "linux-6.8-x86_64@sha256:1111",
            "artifact_root": "runs/test",
            "budget": {"max_cases": 1000, "per_case_timeout_ms": 250},
            "scope": {"mode": "children"},
            "mutator_sequence": ["boundary_integer", "flag_combination"],
        }
    )

    envelope = create_run_manifest_envelope(config)
    envelope.payload["run_id"] = "not-a-uuid"
    try:
        validate_run_manifest_envelope(envelope)
    except SchemaLoadError as exc:
        assert "UUID" in str(exc)
    else:
        raise AssertionError("bad UUID should fail")

    envelope = create_run_manifest_envelope(config)
    envelope.payload["kernel_release"] = ""
    try:
        validate_run_manifest_envelope(envelope)
    except SchemaLoadError as exc:
        assert "kernel_release" in str(exc)
    else:
        raise AssertionError("empty string should fail")

    envelope = create_run_manifest_envelope(config)
    envelope.payload["mutator_sequence"] = []
    try:
        validate_run_manifest_envelope(envelope)
    except SchemaLoadError as exc:
        assert "mutator_sequence" in str(exc)
    else:
        raise AssertionError("empty array should fail")


def test_validator_rejects_wrong_schema_label() -> None:
    config = plan_config_from_dict(
        {
            "seed": 1234,
            "kernel_release": "6.8.0-lab",
            "corpus_revision": "linux-6.8-x86_64@sha256:1111",
            "artifact_root": "runs/test",
            "budget": {"max_cases": 1000, "per_case_timeout_ms": 250},
            "scope": {"mode": "children"},
            "mutator_sequence": ["boundary_integer", "flag_combination"],
        }
    )
    envelope = create_run_manifest_envelope(config)
    mislabeled = OutputEnvelope(
        schema="syscallfuzz.monitor_event",
        schema_version=envelope.schema_version,
        producer=envelope.producer,
        run_id=envelope.run_id,
        timestamp_unix_ns=envelope.timestamp_unix_ns,
        payload=envelope.payload,
    )

    try:
        validate_run_manifest_envelope(mislabeled)
    except SchemaLoadError as exc:
        assert "unexpected schema" in str(exc)
    else:
        raise AssertionError("wrong schema label should fail")
