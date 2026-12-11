"""Build two small, deterministic teaching wheels and their target descriptions."""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
from typing import TypedDict


class Target(TypedDict):
    label: str
    wheel: str
    environment: dict[str, str]
    extras: list[str]


def environment(
    full_python: str,
    system: str,
    machine: str,
    release: str,
    platform_version: str,
) -> dict[str, str]:
    """Describe an explicit CPython target without reading the current host."""
    platforms = {"Linux": "linux", "Windows": "win32", "Darwin": "darwin"}
    return {
        "implementation_name": "cpython",
        "implementation_version": full_python,
        "os_name": "nt" if system == "Windows" else "posix",
        "platform_machine": machine,
        "platform_python_implementation": "CPython",
        "platform_release": release,
        "platform_system": system,
        "platform_version": platform_version,
        "python_full_version": full_python,
        "python_version": ".".join(full_python.split(".")[:2]),
        "sys_platform": platforms[system],
    }


def write_wheel(directory: Path, build: int, requirements: tuple[str, ...]) -> Path:
    name = "demo_consensus"
    stem = f"{name}-1.0"
    info = f"{stem}.dist-info"
    filename = directory / f"{stem}-{build}-py3-none-any.whl"
    metadata = [
        "Metadata-Version: 2.4",
        "Name: demo-consensus",
        "Version: 1.0",
        *(f"Requires-Dist: {requirement}" for requirement in requirements),
    ]
    files = {
        f"{name}/__init__.py": b'"""Example distribution."""\n',
        f"{info}/METADATA": ("\n".join(metadata) + "\n\n").encode(),
        f"{info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: wheel-consensus-example\n"
            f"Root-Is-Purelib: true\nBuild: {build}\nTag: py3-none-any\n\n"
        ).encode(),
    }
    manifest = io.StringIO(newline="")
    writer = csv.writer(manifest, lineterminator="\n")
    for path, data in sorted(files.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
        writer.writerow((path, "sha256=" + digest.decode("ascii"), len(data)))
    writer.writerow((f"{info}/RECORD", "", ""))
    files[f"{info}/RECORD"] = manifest.getvalue().encode()
    with zipfile.ZipFile(filename, "x") as archive:
        for path, data in sorted(files.items()):
            entry = zipfile.ZipInfo(path, date_time=(2025, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data)
    return filename


def write_targets(directory: Path, targets: list[Target]) -> Path:
    path = directory / "targets.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump({"version": 1, "targets": targets}, stream, indent=2)
        stream.write("\n")
    return path


def write_case(
    directory: Path, left: tuple[str, ...], right: tuple[str, ...]
) -> tuple[Path, Path, Path]:
    directory.mkdir(exist_ok=True, parents=True)
    filenames = (
        "demo_consensus-1.0-1-py3-none-any.whl",
        "demo_consensus-1.0-2-py3-none-any.whl",
        "targets.json",
    )
    for filename in filenames:
        if (directory / filename).exists():
            raise FileExistsError(f"already exists: {directory / filename}")
    first = write_wheel(directory, 1, left)
    second = write_wheel(directory, 2, right)
    targets: list[Target] = [
        {
            "label": "linux",
            "wheel": first.name,
            "environment": environment("3.11.9", "Linux", "x86_64", "6.1.0", "#1 SMP"),
            "extras": [],
        },
        {
            "label": "windows",
            "wheel": second.name,
            "environment": environment("3.11.9", "Windows", "AMD64", "10", "10.0.19045"),
            "extras": [],
        },
    ]
    return write_targets(directory, targets), first, second


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory for two wheels and targets.json")
    args = parser.parse_args()
    try:
        paths = write_case(args.directory, (), ('colorama>=0.4; sys_platform == "win32"',))
    except OSError as exc:
        print(f"Could not write demo: {exc}", file=sys.stderr)
        return 2
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
