from __future__ import annotations

import json
import os
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, cast

from syscallfuzz.domain.models import OutputEnvelope


class JsonIoError(RuntimeError):
    pass


def read_json_object(path: Path) -> dict[str, object]:
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise JsonIoError(f"could not read {path}") from exc
    except json.JSONDecodeError as exc:
        raise JsonIoError(f"{path} is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise JsonIoError(f"{path} must contain a JSON object")
    return cast("dict[str, object]", parsed)


def write_envelope_json(path: Path, envelope: OutputEnvelope) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(envelope.as_dict(), sort_keys=True) + "\n", encoding="utf-8")
    except OSError as exc:
        raise JsonIoError(f"could not write {path}") from exc


def append_json_array_object(path: Path, payload: dict[str, object]) -> None:
    if path.is_symlink():
        raise JsonIoError(f"could not write {path}")
    records = list(read_json_array(path)) if path.exists() else []
    records.append(payload)
    _write_json_array(path, records)


def read_envelope_json(path: Path) -> dict[str, object]:
    return read_json_object(path)


def read_json_array(path: Path) -> tuple[dict[str, object], ...]:
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise JsonIoError(f"could not read {path}") from exc
    except json.JSONDecodeError as exc:
        raise JsonIoError(f"{path} is not valid JSON") from exc
    if not isinstance(parsed, list):
        raise JsonIoError(f"{path} must contain a JSON array")
    parsed_array = cast("list[Any]", parsed)
    records: list[dict[str, object]] = []
    for index, item in enumerate(parsed_array, start=1):
        if not isinstance(item, dict):
            raise JsonIoError(f"{path}:{index} must contain a JSON object")
        records.append(cast("dict[str, object]", item))
    return tuple(records)


def _write_json_array(path: Path, records: list[dict[str, object]]) -> None:
    temp_path: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            raise JsonIoError(f"could not write {path}")
        with NamedTemporaryFile(
            "w",
            dir=path.parent,
            delete=False,
            encoding="utf-8",
            newline="\n",
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(json.dumps(records, indent=2, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        temp_path = None
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError as exc:
        raise JsonIoError(f"could not write {path}") from exc
    finally:
        if temp_path is not None:
            with suppress(OSError):
                temp_path.unlink()
