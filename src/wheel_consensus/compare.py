"""Compare direct dependency declarations under explicit PEP 508 environments."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, field

from packaging.markers import Marker, default_environment, prepare_environment
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import Specifier
from packaging.utils import canonicalize_name, canonicalize_version
from packaging.version import Version

from .models import Difference, InputError, Report, Target, Wheel, validate_marker_versions

# Use the installed marker schema for names only. evaluate_prepared reads the
# caller's mapping as given, without merging host values.
_ENVIRONMENT_KEYS = frozenset(default_environment())
_QUOTED = re.compile(r"""'[^']*'|"[^"]*" """, re.VERBOSE)
_EXTRA_INEQUALITY = re.compile(r"\bextra\s*!=|!=\s*extra\b")


def _specifier_text(specifier: Specifier) -> str:
    operator, version = specifier.operator, specifier.version
    if operator == "===":
        return str(specifier)
    # Both ~=1.0.0 and ==1.0.* depend on how many segments were written.
    is_prefix = version.endswith(".*")
    literal = version[:-2] if is_prefix else version
    normalized = canonicalize_version(
        literal, strip_trailing_zero=operator != "~=" and not is_prefix
    )
    return operator + normalized + (".*" if is_prefix else "")


@dataclass(frozen=True)
class _Declaration:
    name: str
    extras: frozenset[str]
    specifiers: frozenset[str]
    url: str | None
    marker: Marker | None

    @classmethod
    def parse(cls, text: str, filename: str) -> _Declaration:
        try:
            req = Requirement(text)
        except (InvalidRequirement, RecursionError) as exc:
            raise InputError(f"{filename}: invalid Requires-Dist {text!r}: {exc}") from exc
        if req.marker is not None:
            # In direct references the URL itself may contain semicolons.
            after_url = text.partition("@")[2].lstrip()[len(req.url) :] if req.url else text
            marker_source = after_url.partition(";")[2]
            if _EXTRA_INEQUALITY.search(_QUOTED.sub("''", marker_source)):
                raise InputError(
                    f"{filename}: deprecated extra != in metadata marker; "
                    "use positive extra == selections for optional dependencies"
                )
        return cls(
            canonicalize_name(req.name),
            frozenset(canonicalize_name(extra) for extra in req.extras),
            frozenset(_specifier_text(item) for item in req.specifier),
            req.url,
            req.marker,
        )


@dataclass
class _Constraints:
    extras: set[str] = field(default_factory=set)
    specifiers: set[str] = field(default_factory=set)
    urls: set[str] = field(default_factory=set)

    def clauses(self, name: str) -> set[str]:
        if self.extras:
            name += "[" + ",".join(sorted(self.extras)) + "]"
        result = {f"{name} @ {url}" for url in self.urls}
        if self.specifiers or not self.urls:
            result.add(name + ",".join(sorted(self.specifiers)))
        return result


def _validate_target(target: Target, filenames: set[str]) -> None:
    if not target.label.strip():
        raise InputError("target label must be nonempty")
    if target.wheel not in filenames:
        raise InputError(f"{target.label}: unknown expected wheel {target.wheel!r}")
    missing = sorted(_ENVIRONMENT_KEYS.difference(target.environment))
    if missing:
        raise InputError(f"{target.label}: missing marker environment keys: {', '.join(missing)}")
    unknown = sorted(target.environment.keys() - _ENVIRONMENT_KEYS)
    if unknown:
        raise InputError(
            f"{target.label}: unsupported marker environment keys: {', '.join(unknown)}"
        )
    if any(not isinstance(value, str) for value in target.environment.values()):
        raise InputError(f"{target.label}: marker environment values must be strings")
    validate_marker_versions(target.environment, target.label)


def _active(
    declarations: frozenset[_Declaration],
    target: Target,
    environment: Mapping[str, str | Set[str]],
) -> frozenset[str]:
    combined: dict[str, _Constraints] = {}
    for row in declarations:
        if row.marker is not None:
            try:
                applies = row.marker.evaluate_prepared(environment)
            except (KeyError, ValueError) as exc:
                raise InputError(
                    f"{target.label}: cannot evaluate metadata marker {str(row.marker)!r}: {exc}"
                ) from exc
            if not applies:
                continue
        constraints = combined.setdefault(row.name, _Constraints())
        constraints.extras.update(row.extras)
        constraints.specifiers.update(row.specifiers)
        if row.url is not None:
            constraints.urls.add(row.url)
    return frozenset(clause for name, values in combined.items() for clause in values.clauses(name))


def _target_environment(target: Target) -> dict[str, str | Set[str]]:
    try:
        extras = frozenset(canonicalize_name(extra, validate=True) for extra in target.extras)
    except (TypeError, ValueError) as exc:
        raise InputError(f"{target.label}: invalid requested extra: {exc}") from exc
    if len(extras) != len(target.extras):
        raise InputError(f"{target.label}: duplicate normalized extra")
    # Even an empty selection is supplied as a set. This keeps undefined
    # operators invalid and preserves packaging's extra == "" empty sentinel.
    # Every host-derived key was validated as present. Preparation also repairs
    # the trailing '+' returned by non-tagged CPython builds.
    environment = prepare_environment(target.environment, context="metadata")
    environment["extra"] = extras
    return environment


def _release(wheels: Sequence[Wheel]) -> tuple[str, str, Mapping[str, frozenset[_Declaration]]]:
    if len(wheels) < 2:
        raise InputError("comparison requires at least two wheels")
    declarations: dict[str, frozenset[_Declaration]] = {}
    identity: tuple[str, Version] | None = None
    display_versions: set[str] = set()
    for wheel in wheels:
        if not wheel.filename or wheel.filename in declarations:
            raise InputError(f"empty or duplicate wheel filename: {wheel.filename!r}")
        try:
            current = (canonicalize_name(wheel.name, validate=True), Version(wheel.version))
        except ValueError as exc:
            raise InputError(f"{wheel.filename}: invalid release identity: {exc}") from exc
        if identity is not None and identity != current:
            raise InputError(
                f"{wheel.filename}: all wheels must describe the same project and version"
            )
        identity = current
        display_versions.add(str(current[1]))
        declarations[wheel.filename] = frozenset(
            _Declaration.parse(text, wheel.filename) for text in wheel.requirements
        )
    assert identity is not None
    version = (
        display_versions.pop() if len(display_versions) == 1 else canonicalize_version(identity[1])
    )
    return identity[0], version, declarations


def compare(wheels: Sequence[Wheel], targets: Sequence[Target]) -> Report:
    """Compare each target's chosen wheel with metadata borrowed from every peer.

    Differences describe declarations active on that target. Overlapping or
    redundant specifiers are retained; this does not solve dependency versions.
    Direct references and version constraints on the same name remain separate
    clauses. An extra equality tests membership in the entire selected set.
    The empty-string sentinel denotes an empty selection.
    """
    project, version, declarations = _release(wheels)
    if not targets:
        raise InputError("comparison requires at least one target")
    labels = tuple(sorted(target.label for target in targets))
    if len(set(labels)) != len(labels):
        raise InputError("target labels must be unique")

    filenames = set(declarations)
    groups = set(declarations.values())
    differences: list[Difference] = []
    for target in sorted(targets, key=lambda item: item.label):
        _validate_target(target, filenames)
        environment = _target_environment(target)
        active = {group: _active(group, target, environment) for group in groups}
        expected = active[declarations[target.wheel]]
        for filename in sorted(filenames):
            other = active[declarations[filename]]
            if expected != other:
                differences.append(
                    Difference(
                        target.label,
                        target.wheel,
                        filename,
                        tuple(sorted(expected - other)),
                        tuple(sorted(other - expected)),
                    )
                )
    return Report(project, version, labels, tuple(differences), len(groups) > 1)
