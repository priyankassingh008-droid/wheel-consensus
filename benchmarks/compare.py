"""Compare wheel dependency-diff signals with independently specified target outcomes."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from importlib.metadata import version
from pathlib import Path
from typing import Any

# The example generator is part of this source checkout, outside the installed package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples.make_demo import Target, environment, write_case, write_targets  # noqa: E402


@dataclass(frozen=True)
class Artifact:
    filename: str
    sha256: str
    size: int
    url: str


ARTIFACTS = (
    Artifact(
        "nmslib-2.1.1-cp39-cp39-manylinux2014_aarch64.whl",
        "3681e3e9160fa9661192c19202402e22151e016cf365621609ae5ca4a4677d21",
        13792143,
        "https://files.pythonhosted.org/packages/8e/95/"
        "d8c595464322fafe539cba88457159c70d9d66c6877602343e0c7651fcdb/"
        "nmslib-2.1.1-cp39-cp39-manylinux2014_aarch64.whl",
    ),
    Artifact(
        "nmslib-2.1.1-cp35-cp35m-macosx_10_14_x86_64.whl",
        "c22ffc3376d41b4b4e63d89ec5db2cf2e2051881827d658c94632800bed87e5b",
        919038,
        "https://files.pythonhosted.org/packages/15/97/"
        "6f7f05cf605601426664ccf665d235a0d20875e606e32ca87496f66b71ce/"
        "nmslib-2.1.1-cp35-cp35m-macosx_10_14_x86_64.whl",
    ),
)

BASELINE_SOURCE = (
    "https://github.com/lupaxa-developers-toolbox/package-autopsy/blob/"
    "981f4bfce35edbda32167a16ee0cec2d0b9ccd8b/src/lupaxa/package_autopsy/diff.py#L46-L48"
)


def verify(path: Path, artifact: Artifact) -> None:
    if path.stat().st_size != artifact.size:
        raise ValueError(f"wrong size: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != artifact.sha256:
        raise ValueError(f"SHA-256 mismatch: {path}")


def cached_wheel(cache: Path, artifact: Artifact, fetch: bool) -> Path:
    path = cache / artifact.filename
    if not path.is_file():
        if not fetch:
            raise FileNotFoundError(f"missing {path}; add --fetch to populate the cache")
        cache.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=cache) as name:
            pending = Path(name) / artifact.filename
            with (
                urllib.request.urlopen(artifact.url, timeout=45) as response,
                pending.open("xb") as output,
            ):
                remaining = artifact.size
                while chunk := response.read(min(1024 * 1024, remaining + 1)):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError(f"download exceeded pinned size: {artifact.filename}")
                    output.write(chunk)
            verify(pending, artifact)
            pending.replace(path)
    verify(path, artifact)
    return path


def raw_requirements(wheel: Path) -> set[str]:
    """Reimplement the baseline's dependency-set operation on wheel METADATA."""
    with zipfile.ZipFile(wheel) as archive:
        (member,) = (name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
        headers = BytesParser(policy=policy.default).parsebytes(archive.read(member))
    return set(headers.get_all("Requires-Dist", []))


ExpectedClauses = dict[str, tuple[tuple[str, ...], tuple[str, ...]]]


@dataclass(frozen=True)
class Case:
    name: str
    targets: Path
    left: Path
    right: Path
    # Per target: expected-wheel-only clauses, peer-wheel-only clauses.
    expected: ExpectedClauses
    raw_drift: bool


def cases(root: Path, cache: Path, fetch: bool) -> list[Case]:
    left, right = (cached_wheel(cache, artifact, fetch) for artifact in ARTIFACTS)
    targets: list[Target] = [
        {
            "label": "linux-aarch64-py39",
            "wheel": left.name,
            "environment": environment("3.9.18", "Linux", "aarch64", "5.10.0", "#1 SMP"),
            "extras": [],
        },
        {
            "label": "macos-x86_64-py35",
            "wheel": right.name,
            "environment": environment(
                "3.5.10", "Darwin", "x86_64", "18.7.0", "Darwin Kernel Version 18.7.0"
            ),
            "extras": [],
        },
    ]
    results = [
        Case(
            "pypi-nmslib-2.1.1",
            write_targets(root, targets),
            left,
            right,
            {
                "linux-aarch64-py39": (("numpy>=1.10",), ("numpy<1.17,>=1.10",)),
                "macos-x86_64-py35": (("numpy<1.17,>=1.10",), ("numpy>=1.10",)),
            },
            True,
        )
    ]
    # The oracle follows these explicit declarations, independently of the checker.
    controls: tuple[tuple[str, tuple[str, ...], tuple[str, ...], ExpectedClauses, bool], ...] = (
        ("identical-reordered", ("alpha", "beta"), ("beta", "alpha"), {}, False),
        ("equivalent-spelling", ("Demo_Pkg>=1",), ("demo-pkg >= 1",), {}, True),
        ("inactive-marker", ('legacy; python_version < "3"',), (), {}, True),
        (
            "windows-only",
            (),
            ('colorama>=0.4; sys_platform == "win32"',),
            {"windows": (("colorama>=0.4",), ())},
            True,
        ),
    )
    for label, first, second, expected, raw in controls:
        target_path, lhs, rhs = write_case(root / label, first, second)
        results.append(Case(label, target_path, lhs, rhs, expected, raw))
    return results


def evaluate(case: Case) -> dict[str, Any]:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "wheel_consensus",
            "check",
            "--targets",
            str(case.targets),
            "--format",
            "json",
            str(case.left),
            str(case.right),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    expected_exit = int(bool(case.expected))
    if result.returncode != expected_exit:
        raise ValueError(
            f"{case.name}: expected exit {expected_exit}, got {result.returncode}: "
            f"{result.stderr or result.stdout}"
        )
    report = json.loads(result.stdout)
    differences = report["differences"]
    observed = sorted(item["target"] for item in differences)
    if observed != sorted(case.expected):
        raise ValueError(f"{case.name}: expected {sorted(case.expected)}, observed {observed}")
    for item in differences:
        clauses = tuple(item["expected_only"]), tuple(item["other_only"])
        if clauses != case.expected[item["target"]]:
            raise ValueError(f"{case.name}: unexpected directional clauses {clauses!r}")
    first, second = raw_requirements(case.left), raw_requirements(case.right)
    if (first != second) != case.raw_drift:
        raise ValueError(f"{case.name}: baseline differs from raw declaration oracle")
    return {
        "case": case.name,
        "source": "PyPI" if case.name.startswith("pypi-") else "synthetic control",
        "expected_affected_targets": sorted(case.expected),
        "baseline_raw_pair_changed": first != second,
        "raw_left_only": sorted(first - second),
        "raw_right_only": sorted(second - first),
        "cli_affected_targets": observed,
        "cli_exit": result.returncode,
        "differences": differences,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, required=True, help="directory for pinned PyPI wheels"
    )
    parser.add_argument(
        "--fetch", action="store_true", help="fetch missing public wheels over HTTPS"
    )
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as name:
            rows = [evaluate(case) for case in cases(Path(name), args.cache.resolve(), args.fetch)]
        summary = {
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "system": platform.system(),
            "machine": platform.machine(),
            "wheel_consensus_version": version("wheel-consensus"),
            "packaging_version": version("packaging"),
            "baseline": "reimplementation of Package Autopsy raw Requires-Dist set comparison",
            "baseline_source": BASELINE_SOURCE,
            "artifacts": {artifact.filename: artifact.sha256 for artifact in ARTIFACTS},
            "pairs": len(rows),
            "targets_per_pair": 2,
            "raw_pair_flags": sum(row["baseline_raw_pair_changed"] for row in rows),
            "raw_flags_with_no_target_difference": sum(
                row["baseline_raw_pair_changed"] and not row["cli_affected_targets"] for row in rows
            ),
            "pairs_with_target_differences": sum(bool(row["cli_affected_targets"]) for row in rows),
            "target_witnesses": sum(len(row["cli_affected_targets"]) for row in rows),
            "cases": rows,
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f"Benchmark failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
