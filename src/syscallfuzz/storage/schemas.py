from __future__ import annotations

import importlib.resources
import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final, cast

from syscallfuzz.domain.models import OutputEnvelope

SCHEMA_FILENAMES: Final[dict[str, str]] = {
    "syscallfuzz.envelope": "envelope.v1.schema.json",
    "syscallfuzz.run_manifest": "run_manifest.v1.schema.json",
    "syscallfuzz.corpus": "corpus.v1.schema.json",
    "syscallfuzz.monitor_event": "monitor_event.v1.schema.json",
    "syscallfuzz.finding": "finding.v1.schema.json",
}


class SchemaLoadError(RuntimeError):
    pass


@dataclass(frozen=True)
class SchemaDocument:
    name: str
    version: str
    body: dict[str, object]


def load_schema(name: str, *, schema_root: Path | None = None) -> SchemaDocument:
    try:
        filename = SCHEMA_FILENAMES[name]
    except KeyError as exc:
        raise SchemaLoadError(f"unknown schema {name!r}") from exc

    raw_schema = _read_schema(filename=filename, schema_root=schema_root)
    body = _decode_schema(raw_schema=raw_schema, filename=filename)
    version = _schema_version(name=name)
    return SchemaDocument(name=name, version=version, body=body)


def validate_run_manifest_envelope(envelope: OutputEnvelope) -> None:
    if envelope.schema != "syscallfuzz.run_manifest":
        raise SchemaLoadError("run manifest envelope has unexpected schema")
    envelope_payload = envelope.as_dict()
    _validate_value(load_schema("syscallfuzz.envelope").body, envelope_payload, "envelope")
    _validate_value(load_schema("syscallfuzz.run_manifest").body, envelope.payload, "payload")


def validate_corpus(payload: dict[str, object]) -> None:
    _validate_value(load_schema("syscallfuzz.corpus").body, payload, "corpus")


def validate_monitor_event_envelope(envelope: OutputEnvelope) -> None:
    if envelope.schema != "syscallfuzz.monitor_event":
        raise SchemaLoadError("monitor event envelope has unexpected schema")
    envelope_payload = envelope.as_dict()
    _validate_value(load_schema("syscallfuzz.envelope").body, envelope_payload, "envelope")
    _validate_value(load_schema("syscallfuzz.monitor_event").body, envelope.payload, "payload")


def validate_finding_envelope(envelope: OutputEnvelope) -> None:
    if envelope.schema != "syscallfuzz.finding":
        raise SchemaLoadError("finding envelope has unexpected schema")
    envelope_payload = envelope.as_dict()
    _validate_value(load_schema("syscallfuzz.envelope").body, envelope_payload, "envelope")
    _validate_value(load_schema("syscallfuzz.finding").body, envelope.payload, "payload")
    _validate_finding_consistency(envelope)


def _read_schema(*, filename: str, schema_root: Path | None) -> str:
    if schema_root is not None:
        try:
            return (schema_root / filename).read_text(encoding="utf-8")
        except OSError as exc:
            raise SchemaLoadError(f"could not read schema {filename!r}") from exc

    try:
        schema_resource = importlib.resources.files("syscallfuzz.schemas").joinpath(filename)
        return schema_resource.read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError, OSError):
        repo_schema = Path.cwd() / "schemas" / "syscallfuzz" / filename
        try:
            return repo_schema.read_text(encoding="utf-8")
        except OSError as exc:
            raise SchemaLoadError(f"could not read schema {filename!r}") from exc


def _decode_schema(*, raw_schema: str, filename: str) -> dict[str, object]:
    try:
        parsed = json.loads(raw_schema)
    except json.JSONDecodeError as exc:
        raise SchemaLoadError(f"{filename} is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise SchemaLoadError(f"{filename} is not a JSON object")
    return cast("dict[str, object]", parsed)


def _schema_version(*, name: str) -> str:
    if name in SCHEMA_FILENAMES:
        return "1.0.0"
    raise SchemaLoadError(f"unknown schema {name!r}")


def _validate_value(schema: dict[str, object], value: object, label: str) -> None:
    expected_type = schema.get("type")
    if isinstance(expected_type, str):
        _validate_type(expected_type=expected_type, value=value, label=label)

    const = schema.get("const")
    if const is not None and value != const:
        raise SchemaLoadError(f"{label} must equal {const!r}")

    enum_values = schema.get("enum")
    if isinstance(enum_values, list) and value not in enum_values:
        raise SchemaLoadError(f"{label} must be one of {enum_values!r}")

    minimum = schema.get("minimum")
    if isinstance(minimum, int) and (
        not isinstance(value, int) or isinstance(value, bool) or value < minimum
    ):
        raise SchemaLoadError(f"{label} must be an integer greater than or equal to {minimum}")

    min_length = schema.get("minLength")
    if isinstance(min_length, int) and (not isinstance(value, str) or len(value) < min_length):
        raise SchemaLoadError(f"{label} must be at least {min_length} character(s)")

    min_items = schema.get("minItems")
    if isinstance(min_items, int):
        if not isinstance(value, list):
            raise SchemaLoadError(f"{label} must contain at least {min_items} item(s)")
        array_for_length = cast("list[object]", value)
        if len(array_for_length) < min_items:
            raise SchemaLoadError(f"{label} must contain at least {min_items} item(s)")

    max_items = schema.get("maxItems")
    if isinstance(max_items, int):
        if not isinstance(value, list):
            raise SchemaLoadError(f"{label} must contain at most {max_items} item(s)")
        array_for_length = cast("list[object]", value)
        if len(array_for_length) > max_items:
            raise SchemaLoadError(f"{label} must contain at most {max_items} item(s)")

    pattern = schema.get("pattern")
    if isinstance(pattern, str) and (
        not isinstance(value, str) or re.fullmatch(pattern, value) is None
    ):
        raise SchemaLoadError(f"{label} must match pattern {pattern!r}")

    value_format = schema.get("format")
    if value_format == "uuid":
        uuid_value = cast("object", value)
        _validate_uuid(value=uuid_value, label=label)

    item_schema = schema.get("items")
    if isinstance(value, list) and isinstance(item_schema, dict):
        array_value = cast("list[object]", value)
        item_schema_payload = cast("dict[str, object]", item_schema)
        for index, item in enumerate(array_value):
            _validate_value(item_schema_payload, item, f"{label}[{index}]")

    if not isinstance(value, dict):
        return
    object_value = cast("dict[str, object]", value)

    required = schema.get("required")
    if required is not None:
        if not isinstance(required, list):
            raise SchemaLoadError(f"{label} schema has invalid required fields")
        required_items = cast("list[object]", required)
        if not all(isinstance(item, str) for item in required_items):
            raise SchemaLoadError(f"{label} schema has invalid required fields")
        required_fields = cast("list[str]", required_items)
        missing = [field for field in required_fields if field not in object_value]
        if missing:
            raise SchemaLoadError(f"{label} missing required fields: {', '.join(missing)}")

    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return
    property_schemas = cast("dict[str, object]", properties)

    if schema.get("additionalProperties") is False:
        extra_fields = sorted(set(object_value) - set(property_schemas))
        if extra_fields:
            raise SchemaLoadError(f"{label} has extra fields: {', '.join(extra_fields)}")

    for field, field_schema in property_schemas.items():
        if field not in object_value:
            continue
        if not isinstance(field_schema, dict):
            raise SchemaLoadError(f"{label}.{field} schema is invalid")
        _validate_value(
            cast("dict[str, object]", field_schema), object_value[field], f"{label}.{field}"
        )


def _validate_type(*, expected_type: str, value: object, label: str) -> None:
    if expected_type == "object" and not isinstance(value, dict):
        raise SchemaLoadError(f"{label} must be an object")
    if expected_type == "array" and not isinstance(value, list):
        raise SchemaLoadError(f"{label} must be an array")
    if expected_type == "string" and not isinstance(value, str):
        raise SchemaLoadError(f"{label} must be a string")
    if expected_type == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
        raise SchemaLoadError(f"{label} must be an integer")


def _validate_finding_consistency(envelope: OutputEnvelope) -> None:
    payload_run_id = envelope.payload.get("run_id")
    if payload_run_id != envelope.run_id:
        raise SchemaLoadError("finding envelope run_id must match payload run_id")
    artifact_refs = envelope.payload.get("artifact_refs")
    if artifact_refs is None:
        return
    if not isinstance(artifact_refs, list):
        raise SchemaLoadError("finding artifact_refs must be an array")
    artifact_ref_values = cast("list[object]", artifact_refs)
    for index, raw_ref in enumerate(artifact_ref_values):
        if not isinstance(raw_ref, dict):
            raise SchemaLoadError(f"finding artifact_refs[{index}] must be an object")
        ref = cast("dict[str, object]", raw_ref)
        path = ref.get("path")
        if not isinstance(path, str) or not _is_safe_artifact_ref_path(path):
            raise SchemaLoadError(f"finding artifact_refs[{index}].path must be relative")


def _is_safe_artifact_ref_path(path: str) -> bool:
    artifact_path = PurePosixPath(path)
    return not artifact_path.is_absolute() and ".." not in artifact_path.parts


def _validate_uuid(*, value: object, label: str) -> None:
    if not isinstance(value, str):
        raise SchemaLoadError(f"{label} must be a UUID string")
    try:
        uuid.UUID(value)
    except ValueError as exc:
        raise SchemaLoadError(f"{label} must be a UUID string") from exc
