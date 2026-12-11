"""Read the identity and dependency declarations from a local wheel."""

from __future__ import annotations

import re
from email import policy
from email.parser import Parser
from pathlib import Path, PureWindowsPath
from zipfile import BadZipFile, ZipFile, ZipInfo

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

from .models import InputError, Wheel

_MAX_METADATA_BYTES = 8 * 1024 * 1024
_METADATA_VERSIONS = {"1.1", "1.2", "2.1", "2.2", "2.3", "2.4", "2.5", "2.6"}
_TAG_COMPONENT = re.compile(r"[a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)*")
_FOLD = re.compile(r"(?:\r\n|\n|\r)(?=[ \t])")


def _wheel_identity(filename: str) -> tuple[str, Version]:
    name, version, _, _ = parse_wheel_filename(filename)
    # packaging 25 accepts some malformed names and empty tag components.
    fields = filename.removesuffix(".whl").split("-")
    canonicalize_name(fields[0], validate=True)
    if not all(_TAG_COMPONENT.fullmatch(field) for field in fields[-3:]):
        raise ValueError("invalid wheel compatibility tag")
    return name, version


def _metadata_member(archive: ZipFile, name: str, version: Version) -> ZipInfo:
    directories: set[str] = set()
    metadata: list[ZipInfo] = []
    for member in archive.infolist():
        path = member.orig_filename
        parts = path.removesuffix("/").split("/")
        if (
            "\\" in path
            or "\x00" in path
            or PureWindowsPath(parts[0]).drive
            or any(part in {"", ".", ".."} for part in parts)
        ):
            raise ValueError(f"invalid ZIP member path {path!r}")
        root = parts[0]
        if root.endswith(".dist-info"):
            directories.add(root)
            if path == root or (parts[1:2] == ["METADATA"] and path != f"{root}/METADATA"):
                raise ValueError(f"invalid .dist-info member {path!r}")
            if path == f"{root}/METADATA":
                metadata.append(member)

    if len(directories) != 1 or len(metadata) != 1:
        raise ValueError("expected exactly one root .dist-info directory and one METADATA")
    root = directories.pop()
    raw_name, _, raw_version = root.removesuffix(".dist-info").rpartition("-")
    if canonicalize_name(raw_name, validate=True) != name or Version(raw_version) != version:
        raise ValueError(f"{root!r} identity differs from the wheel filename")
    return metadata[0]


def _read_declarations(data: bytes, name: str, version: Version) -> tuple[str, ...]:
    message = Parser(policy=policy.compat32).parsestr(data.decode("utf-8"), headersonly=True)
    if message.defects or message.get_unixfrom() is not None:
        raise ValueError("malformed METADATA headers")
    fields: dict[str, list[str]] = {}
    for key, raw in message.raw_items():
        key = key.lower()
        if key in {"metadata-version", "name", "version", "requires-dist"}:
            fields.setdefault(key, []).append(_FOLD.sub("", raw).strip())
    for key in ("metadata-version", "name", "version"):
        if len(fields.get(key, [])) != 1:
            raise ValueError(f"METADATA requires exactly one {key} header")
    metadata_version = fields["metadata-version"][0]
    if metadata_version not in _METADATA_VERSIONS:
        raise ValueError(f"unsupported Metadata-Version {metadata_version!r}")
    if (
        canonicalize_name(fields["name"][0], validate=True) != name
        or Version(fields["version"][0]) != version
    ):
        raise ValueError("METADATA identity differs from the wheel filename")

    requirements = fields.get("requires-dist", [])
    if metadata_version == "1.1" and requirements:
        raise ValueError("Requires-Dist requires Metadata-Version 1.2 or later")
    for item in requirements:
        try:
            Requirement(item)
        except InvalidRequirement as exc:
            raise ValueError(f"invalid Requires-Dist {item!r}: {exc}") from exc
    return tuple(requirements)


def read_wheel(path: Path) -> Wheel:
    """Read one local archive without unpacking or importing its contents.

    Return the normalized project name, filename version, and unfolded raw
    Requires-Dist values. Raise InputError for invalid or unreadable input.
    METADATA has an 8 MiB uncompressed size limit.
    """
    try:
        name, version = _wheel_identity(path.name)
        if not path.is_file():
            raise ValueError("expected a local regular file")
        with ZipFile(path) as archive:
            member = _metadata_member(archive, name, version)
            if member.file_size > _MAX_METADATA_BYTES:
                raise ValueError("METADATA exceeds the 8 MiB size limit")
            # zipfile dispatches to runtime-specific compression codecs, which
            # expose different exception types for malformed member data.
            try:
                with archive.open(member) as source:
                    data = source.read(_MAX_METADATA_BYTES + 1)
            except Exception as exc:
                raise ValueError(f"cannot read METADATA: {exc}") from exc
        requirements = _read_declarations(data, name, version)
    except (BadZipFile, OSError, EOFError, RuntimeError, ValueError) as exc:
        raise InputError(f"{path.name}: {exc}") from exc
    return Wheel(path.name, name, str(version), requirements)
