"""Public records used by the artifact reader and comparison engine."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from packaging.version import InvalidVersion, Version


class InputError(ValueError):
    """An artifact, target profile, or combination of inputs cannot be assessed."""


def validate_marker_versions(environment: Mapping[str, str], context: str) -> None:
    """Check version fields after the caller has verified the marker keys and types."""
    for key in ("python_version", "implementation_version", "python_full_version"):
        value = environment[key]
        # CPython development builds can expose a trailing '+' in platform.python_version().
        if key == "python_full_version" and value.endswith("+"):
            value += "local"
        try:
            parsed = Version(value)
        except InvalidVersion as exc:
            raise InputError(f"{context}: {key} requires a valid version") from exc
        if key == "python_full_version" and environment["python_version"] != (
            f"{parsed.major}.{parsed.minor}"
        ):
            raise InputError(f"{context}: python_version must match the major.minor of {key}")


@dataclass(frozen=True)
class Wheel:
    """One release artifact with its original PEP 508 dependency declarations."""

    filename: str
    name: str
    version: str
    requirements: tuple[str, ...]


@dataclass(frozen=True)
class Target:
    """The wheel a target installs, its marker environment, and requested extras."""

    label: str
    wheel: str
    environment: Mapping[str, str]
    extras: tuple[str, ...] = ()


@dataclass(frozen=True)
class Difference:
    """Active clauses lost or gained when the other wheel supplies metadata."""

    target: str
    expected_wheel: str
    other_wheel: str
    expected_only: tuple[str, ...]
    other_only: tuple[str, ...]


@dataclass(frozen=True)
class Report:
    """Dependency comparisons for the caller's explicit target selections."""

    project: str
    version: str
    targets: tuple[str, ...]
    differences: tuple[Difference, ...]
    structural_drift: bool
