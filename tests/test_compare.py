from __future__ import annotations

from dataclasses import replace
from typing import cast

import pytest

from wheel_consensus.compare import compare
from wheel_consensus.models import Difference, InputError, Target, Wheel

# These describe a target completely and do not depend on the machine running CI.
WINDOWS = {
    "implementation_name": "cpython",
    "implementation_version": "3.12.5",
    "os_name": "nt",
    "platform_machine": "AMD64",
    "platform_release": "10",
    "platform_system": "Windows",
    "platform_version": "10.0.19045",
    "python_full_version": "3.12.5",
    "platform_python_implementation": "CPython",
    "python_version": "3.12",
    "sys_platform": "win32",
}
A = Wheel("a.whl", "Demo_Lib", "1.0.0", ())
B = Wheel("b.whl", "demo-lib", "1", ())
WIN = Target("windows", "a.whl", WINDOWS)


def _wheels(left: tuple[str, ...], right: tuple[str, ...]) -> list[Wheel]:
    return [replace(A, requirements=left), replace(B, requirements=right)]


def test_same_release_with_distinct_spellings() -> None:
    wheels = _wheels(
        ("a_pkg[EX_TRA,one] (>=1.0.0,!=2.0)", "b"),
        ("B", "A-Pkg[ONE,ex-tra]!=2,>=1", "b"),
    )
    result = compare(wheels, [WIN])
    assert result.project == "demo-lib"
    assert result.version == "1"
    assert result.targets == ("windows",)
    assert result.differences == ()
    assert not result.structural_drift


def test_preserves_shared_pep_440_version_for_display() -> None:
    result = compare([A, replace(B, version="1.0.0")], [WIN])
    assert result.version == "1.0.0"


def test_non_tagged_cpython_version_matches_target_marker() -> None:
    target = replace(WIN, environment=dict(WINDOWS, python_full_version="3.12.5+"))
    wheels = _wheels(('dep; python_full_version >= "3.12"',), ())
    assert compare(wheels, [target]).differences[0].expected_only == ("dep",)


def test_reports_only_dependencies_active_in_each_target() -> None:
    wheels = _wheels(
        ('win-runtime; sys_platform == "win32"', 'base>=3; python_version >= "3.11"'),
        ('linux-runtime; sys_platform == "linux"', "base>=3"),
    )
    linux = Target(
        "linux",
        "b.whl",
        dict(WINDOWS, sys_platform="linux", os_name="posix", platform_system="Linux"),
    )
    other = replace(A, filename="c.whl", requirements=wheels[0].requirements)
    result = compare([other, *wheels], [WIN, linux])
    assert result == compare([*reversed(wheels), other], [linux, WIN])
    assert result.targets == ("linux", "windows")
    assert result.structural_drift
    assert result.differences == (
        Difference("linux", "b.whl", "a.whl", ("linux-runtime",), ()),
        Difference("linux", "b.whl", "c.whl", ("linux-runtime",), ()),
        Difference("windows", "a.whl", "b.whl", ("win-runtime",), ()),
    )


def test_active_child_extras_and_constraints_merge_under_full_selection() -> None:
    wheels = _wheels(
        (
            'dep[x]>=1; extra == "docs-test"',
            'DEP[Y]!=2; extra == "docs-test"',
            'dep<4; extra == "test"',
            'unused; extra == "other"',
            "base",
        ),
        ("dep[x,y]<4,!=2,>=1", "base"),
    )
    extras = replace(WIN, extras=("Docs_Test", "test"))
    assert compare(wheels, [extras]).differences == ()
    base = compare(wheels, [WIN])
    assert base.differences[0].expected_only == ()
    assert base.differences[0].other_only == ("dep[x,y]!=2,<4,>=1",)
    assert base.structural_drift


@pytest.mark.parametrize(
    ("extras", "active"),
    [
        ((), ("base-only",)),
        (("feature_a",), ()),
        (("feature_b",), ()),
        (("feature_a", "feature_b"), ("both",)),
    ],
)
def test_complete_selected_extras_and_empty_sentinel(
    extras: tuple[str, ...], active: tuple[str, ...]
) -> None:
    wheels = _wheels(
        ('both; extra == "feature-a" and extra == "feature-b"', 'base-only; extra == ""'), ()
    )
    result = compare(wheels, [replace(WIN, extras=extras)])
    assert result.structural_drift
    assert tuple(item for diff in result.differences for item in diff.expected_only) == active


def test_marker_rewrites_detected_structurally_without_target_difference() -> None:
    wheels = _wheels(('dep; sys_platform == "win32"',), ('dep; os_name == "nt"',))
    result = compare(wheels, [WIN])
    assert result.structural_drift
    assert result.differences == ()


def test_direct_urls_and_constraints_are_retained() -> None:
    wheels = _wheels(
        ("d[Y] @ https://example.org/a.whl", "D[x]>=2", "d @ https://example.org/b.whl"),
        ("d[X,y] @ https://example.org/a.whl", "d"),
    )
    result = compare(wheels, [WIN])
    assert result.differences[0].expected_only == (
        "d[x,y] @ https://example.org/b.whl",
        "d[x,y]>=2",
    )
    assert result.differences[0].other_only == ()


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("s~=1.0.0", "s~=1.0"),
        ("s!=1.0.*", "s!=1.*"),
        ("s===1.00", "s===1.0"),
        ("s @ https://example.org/a", "s @ https://example.org/b"),
        ("s>=1,>=2", "s>=2"),
    ],
)
def test_preserves_distinct_obligations(left: str, right: str) -> None:
    result = compare(_wheels((left,), (right,)), [WIN])
    assert result.structural_drift
    assert result.differences


@pytest.mark.parametrize(
    "marker",
    [
        '"tag" in extras',
        '"test" in dependency_groups',
        'extra == "" or ("tag" in extras and sys_platform == "win32")',
        '(sys_platform == "linux" and "doc" in dependency_groups) or os_name == "nt"',
        'platform_machine ~= "next"',
    ],
)
def test_rejects_lockfile_only_markers(marker: str) -> None:
    with pytest.raises(InputError, match="metadata marker"):
        compare(_wheels((f"dep; {marker}",), ()), [WIN])


def test_allows_same_word_in_marker_string_literal() -> None:
    wheels = _wheels(('dep; extra == "extras"',), ())
    assert compare(wheels, [replace(WIN, extras=("extras",))]).differences


@pytest.mark.parametrize("extras", [(), ("docs", "test")])
@pytest.mark.parametrize(
    ("marker", "message"),
    [
        ('extra != "docs"', "deprecated extra !="),
        ('"test" != extra', "deprecated extra !="),
        ('sys_platform == "win32" or extra != "docs"', "deprecated extra !="),
        ('extra in "docs"', "cannot evaluate metadata marker"),
        ('extra < "docs"', "cannot evaluate metadata marker"),
    ],
)
def test_unsupported_extra_operators_fail_for_all_selections(
    extras: tuple[str, ...], marker: str, message: str
) -> None:
    with pytest.raises(InputError, match=message):
        compare(_wheels((f"d; {marker}",), ()), [replace(WIN, extras=extras)])


def test_operator_looking_text_inside_url_and_literal_is_ordinary_data() -> None:
    req = """d @ https://example.org/;extra!=v ; platform_release == 'a"extra != x'"""
    wheels = _wheels((req,), ())
    target = replace(WIN, environment=dict(WINDOWS, platform_release='a"extra != x'))
    assert compare(wheels, [target]).differences[0].expected_only == (
        "d @ https://example.org/;extra!=v",
    )


@pytest.mark.parametrize(
    ("wheels", "targets", "message"),
    [
        ([A], [WIN], "two wheels"),
        ([A, A], [WIN], "duplicate wheel"),
        ([A, replace(B, filename="")], [WIN], "empty"),
        ([A, replace(B, version="2")], [WIN], "same project and version"),
        ([A, replace(B, name="Other")], [WIN], "same project and version"),
        ([A, replace(B, version="1.*")], [WIN], "invalid release identity"),
        ([A, replace(B, name="a b")], [WIN], "invalid release identity"),
        ([A, replace(B, requirements=("???",))], [WIN], "invalid Requires-Dist"),
        ([A, B], [], "one target"),
        ([A, B], [WIN, WIN], "unique"),
        ([A, B], [replace(WIN, label=" ")], "nonempty"),
        ([A, B], [replace(WIN, wheel="other.whl")], "unknown expected wheel"),
        ([A, B], [replace(WIN, environment={})], "missing marker"),
        ([A, B], [replace(WIN, environment=dict(WINDOWS, python_version="bad"))], "valid version"),
        (
            [A, B],
            [replace(WIN, environment=dict(WINDOWS, python_version="3.11"))],
            "python_version",
        ),
        ([A, B], [replace(WIN, environment=dict(WINDOWS, extra="inject"))], "unsupported marker"),
        ([A, B], [replace(WIN, extras=("bad extra",))], "invalid requested extra"),
        ([A, B], [replace(WIN, extras=("foo.bar", "FOO-BAR"))], "duplicate normalized extra"),
        ([A, B], [replace(WIN, environment=dict(WINDOWS, os_name=cast(str, None)))], "strings"),
    ],
)
def test_rejects_invalid_inputs(wheels: list[Wheel], targets: list[Target], message: str) -> None:
    with pytest.raises(InputError, match=message):
        compare(wheels, targets)
