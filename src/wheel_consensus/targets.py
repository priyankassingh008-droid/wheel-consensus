"""Read and capture explicit PEP 508 marker environments."""

from __future__ import annotations

import codecs
import json
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from packaging.markers import default_environment
from packaging.utils import (
    InvalidName,
    InvalidWheelFilename,
    canonicalize_name,
    parse_wheel_filename,
)

from .models import InputError, Target, validate_marker_versions

MAX_DOCUMENT_BYTES = 1024 * 1024
_ENV_KEYS = frozenset(default_environment())


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def _object(value: object, context: str, keys: set[str] | frozenset[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise InputError(f"{context} must be a JSON object")
    fields = cast("dict[str, object]", value)
    missing = sorted(keys - fields.keys())
    unknown = sorted(fields.keys() - keys)
    if missing or unknown:
        raise InputError(f"{context} has missing fields {missing!r} and unknown fields {unknown!r}")
    return fields


def _string(value: object, context: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise InputError(f"{context} requires a {'string' if allow_empty else 'nonempty string'}")
    if value and not value.isprintable():
        raise InputError(f"{context} contains a non-printable character")
    return value


def _target(value: object, context: str) -> Target:
    entry = _object(value, context, {"label", "wheel", "environment", "extras"})
    label = _string(entry["label"], f"{context}.label")
    wheel = _string(entry["wheel"], f"{context}.wheel")
    if "/" in wheel or "\\" in wheel:
        raise InputError(f"{context}.wheel requires a wheel filename without a path")
    try:
        parse_wheel_filename(wheel)
    except InvalidWheelFilename as exc:
        raise InputError(f"{context}.wheel has invalid wheel filename {wheel!r}") from exc
    raw_env = _object(entry["environment"], f"{context}.environment", _ENV_KEYS)
    environment = {
        key: _string(val, f"{context}.environment.{key}", allow_empty=True)
        for key, val in raw_env.items()
    }
    validate_marker_versions(environment, f"{context}.environment")
    raw_extras = entry["extras"]
    if not isinstance(raw_extras, list):
        raise InputError(f"{context}.extras must be a JSON array")
    extras: set[str] = set()
    for raw_extra in raw_extras:
        extra = _string(raw_extra, f"{context}.extras")
        try:
            name = canonicalize_name(extra, validate=True)
        except InvalidName as exc:
            raise InputError(f"{context}.extras contains an invalid extra name {extra!r}") from exc
        if name in extras:
            raise InputError(f"{context}.extras repeats the normalized extra {name!r}")
        extras.add(name)
    return Target(label=label, wheel=wheel, environment=environment, extras=tuple(sorted(extras)))


def capture_target(label: str, wheel: str, extras: Sequence[str]) -> Target:
    """Capture the running interpreter's marker environment for one artifact."""
    return _target(
        {
            "label": label,
            "wheel": wheel,
            "environment": default_environment(),
            "extras": list(extras),
        },
        "target",
    )


def load_targets(path: Path) -> tuple[Target, ...]:
    """Read a version 1 target document in UTF-8 or BOM-marked UTF-16."""
    try:
        if not path.is_file():
            raise InputError(f"expected a regular targets file at {str(path)!r}")
        with path.open("rb") as stream:
            data = stream.read(MAX_DOCUMENT_BYTES + 1)
    except OSError as exc:
        raise InputError(f"cannot read targets file {str(path)!r}: {exc.strerror}") from exc
    if len(data) > MAX_DOCUMENT_BYTES:
        raise InputError(f"targets file exceeds {MAX_DOCUMENT_BYTES} bytes")
    try:
        encoding = (
            "utf-16" if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
        )
        raw: object = json.loads(data.decode(encoding), object_pairs_hook=_unique_object)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise InputError(f"invalid targets file {str(path)!r}: {exc}") from exc
    document = _object(raw, "target document", {"version", "targets"})
    if type(document["version"]) is not int or document["version"] != 1:
        raise InputError("target document version must be the integer 1")
    values = document["targets"]
    if not isinstance(values, list) or not values:
        raise InputError("targets must be a nonempty JSON array")
    targets = tuple(_target(value, f"targets[{i}]") for i, value in enumerate(values))
    if len({target.label for target in targets}) != len(targets):
        raise InputError("target labels must be unique")
    return targets
