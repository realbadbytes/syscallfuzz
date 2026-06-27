from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from syscallfuzz.domain.models import (
    MonitorEvent,
    MonitorEventKind,
    MonitorEventScope,
    OutputEnvelope,
)
from syscallfuzz.storage.schemas import (
    SCHEMA_FILENAMES,
    SchemaLoadError,
    load_schema,
    validate_corpus,
    validate_monitor_event_envelope,
)

SCHEMA_ROOT = Path(__file__).resolve().parents[1] / "schemas" / "syscallfuzz"


@pytest.mark.parametrize("schema_name", sorted(SCHEMA_FILENAMES))
def test_registered_schema_loads(schema_name: str) -> None:
    document = load_schema(schema_name, schema_root=SCHEMA_ROOT)

    assert document.name == schema_name
    assert document.version == "1.0.0"
    assert document.body["title"] == schema_name


def test_unknown_schema_fails_closed() -> None:
    with pytest.raises(SchemaLoadError):
        load_schema("syscallfuzz.unknown", schema_root=SCHEMA_ROOT)


def test_default_schema_loads_from_package_resources() -> None:
    document = load_schema("syscallfuzz.envelope")

    assert document.body["title"] == "syscallfuzz.envelope"


@pytest.mark.parametrize("schema_name", sorted(SCHEMA_FILENAMES))
def test_package_schema_resource_matches_canonical_schema(schema_name: str) -> None:
    package_document = load_schema(schema_name)
    canonical_document = load_schema(schema_name, schema_root=SCHEMA_ROOT)

    assert package_document.body == canonical_document.body


def test_envelope_schema_allows_registered_corpus_contract() -> None:
    envelope_schema = load_schema("syscallfuzz.envelope", schema_root=SCHEMA_ROOT).body
    raw_properties = envelope_schema["properties"]
    assert isinstance(raw_properties, dict)
    properties = cast("dict[str, object]", raw_properties)
    raw_schema_property = properties["schema"]
    assert isinstance(raw_schema_property, dict)
    schema_property = cast("dict[str, object]", raw_schema_property)
    enum_values = schema_property["enum"]
    assert isinstance(enum_values, list)

    assert "syscallfuzz.corpus" in enum_values


def test_missing_schema_file_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(SchemaLoadError, match="could not read schema"):
        load_schema("syscallfuzz.envelope", schema_root=tmp_path)


def test_malformed_schema_file_fails_closed(tmp_path: Path) -> None:
    (tmp_path / "envelope.v1.schema.json").write_text("{", encoding="utf-8")

    with pytest.raises(SchemaLoadError, match="not valid JSON"):
        load_schema("syscallfuzz.envelope", schema_root=tmp_path)


def test_monitor_event_envelope_validates() -> None:
    event = MonitorEvent(
        event_id="00000000-0000-4000-8000-000000000002",
        pid=4242,
        tid=4242,
        euid=0,
        egid=0,
        cap_effective="0000000000000001",
        scope=MonitorEventScope.CHILD,
        event_kind=MonitorEventKind.SYSCALL_ENTER,
        syscall="openat",
        syscall_nr=257,
    )
    envelope = OutputEnvelope(
        schema="syscallfuzz.monitor_event",
        schema_version="1.0.0",
        producer="syscallfuzz.monitor",
        run_id="00000000-0000-4000-8000-000000000001",
        timestamp_unix_ns=1710000000000000000,
        payload=cast("dict[str, object]", event.as_dict()),
    )

    validate_monitor_event_envelope(envelope)


def test_corpus_payload_validates() -> None:
    validate_corpus(
        {
            "schema_version": "1.0.0",
            "corpus_revision": "linux-6.8-x86_64@sha256:1111",
            "abi": "linux-x86_64",
            "syscalls": [
                {
                    "case_id": "openat-empty-path",
                    "syscall": "openat",
                    "syscall_nr": 257,
                    "args": [{"name": "filename", "type": "cstring", "value": ""}],
                }
            ],
        }
    )


def test_monitor_event_envelope_rejects_wrong_schema_label() -> None:
    event = MonitorEvent(
        event_id="00000000-0000-4000-8000-000000000002",
        pid=4242,
        tid=4242,
        euid=0,
        egid=0,
        cap_effective="0000000000000001",
        scope=MonitorEventScope.CHILD,
        event_kind=MonitorEventKind.PROCESS_EXEC,
    )
    envelope = OutputEnvelope(
        schema="syscallfuzz.run_manifest",
        schema_version="1.0.0",
        producer="syscallfuzz.monitor",
        run_id="00000000-0000-4000-8000-000000000001",
        timestamp_unix_ns=1710000000000000000,
        payload=cast("dict[str, object]", event.as_dict()),
    )

    with pytest.raises(SchemaLoadError, match="unexpected schema"):
        validate_monitor_event_envelope(envelope)


def test_monitor_event_envelope_rejects_invalid_cap_mask() -> None:
    event = MonitorEvent(
        event_id="00000000-0000-4000-8000-000000000002",
        pid=4242,
        tid=4242,
        euid=0,
        egid=0,
        cap_effective="not-a-cap-mask",
        scope=MonitorEventScope.CHILD,
        event_kind=MonitorEventKind.PROCESS_EXEC,
    )
    envelope = OutputEnvelope(
        schema="syscallfuzz.monitor_event",
        schema_version="1.0.0",
        producer="syscallfuzz.monitor",
        run_id="00000000-0000-4000-8000-000000000001",
        timestamp_unix_ns=1710000000000000000,
        payload=cast("dict[str, object]", event.as_dict()),
    )

    with pytest.raises(SchemaLoadError, match="cap_effective"):
        validate_monitor_event_envelope(envelope)
