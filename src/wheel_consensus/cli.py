"""Commands for capturing marker environments and checking wheel releases."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError, version
from itertools import pairwise
from pathlib import Path
from typing import NoReturn

from .compare import compare
from .models import InputError, Report
from .targets import capture_target, load_targets
from .wheels import read_wheel


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise InputError(f"{message}. See '{self.prog} --help' for usage.")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="wheel-consensus",
        description="Compare dependency declarations across wheels of one Python release.",
        epilog="Run 'wheel-consensus capture --help' or 'wheel-consensus check --help' for examples.",
    )
    try:
        installed_version = version("wheel-consensus")
    except PackageNotFoundError:
        installed_version = "(source checkout)"
    parser.add_argument("--version", action="version", version=f"%(prog)s {installed_version}")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "check",
        help="compare dependencies against explicit target environments",
        description="Evaluate each wheel's Requires-Dist entries under each supplied target.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples (POSIX shell expands dist/*.whl):\n"
            "  wheel-consensus check --targets targets.json --format json dist/*.whl\n"
            "  wheel-consensus check --targets linux.json --targets windows.json dist/*.whl\n"
            "In shells without wildcard expansion, pass each wheel path explicitly.\n\n"
            "Exit codes: 0 = no difference witnessed on these targets, 1 = witnessed difference,\n"
            "2 = invalid input. Structural drift alone exits 0. Review differences against\n"
            "the target wheel and add explicit markers where the release intends variation."
        ),
    )
    check.add_argument(
        "--targets",
        dest="paths",
        action="append",
        required=True,
        type=Path,
        metavar="FILE",
        help="target document (repeat for files from separate runners)",
    )
    check.add_argument("--format", choices=("text", "json"), default="text", help="report format")
    check.add_argument(
        "wheels",
        nargs="+",
        type=Path,
        metavar="WHEEL",
        help="two or more wheels of the same release",
    )
    capture = commands.add_parser(
        "capture",
        help="write a target document for the current interpreter to stdout",
        description="Capture this interpreter's full marker environment as version 1 JSON.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Example:\n  wheel-consensus capture --wheel example-1.0-py3-none-any.whl "
            "--label linux > linux.json\n\n"
            "Use the exact filename of the wheel chosen for this target. Pass each runner's\n"
            "capture to check with a separate --targets option."
        ),
    )
    capture.add_argument("--wheel", required=True, metavar="FILENAME", help="target wheel basename")
    capture.add_argument("--label", required=True, help="unique target label")
    capture.add_argument(
        "--extra", action="append", default=[], help="requested extra (repeatable)"
    )
    return parser


def _render_text(report: Report) -> str:
    count = len(report.targets)
    lines = [f"{report.project} {report.version} | {count} {'target' if count == 1 else 'targets'}"]
    if report.structural_drift:
        lines.append("The wheels contain differing dependency declarations.")
    if not report.differences:
        lines.append("No target-specific difference witnessed on the supplied targets.")
    else:
        lines.append("Each comparison uses the same target environment for both wheels.")
    for diff in report.differences:
        lines.extend(
            [
                f"Target {diff.target}: {diff.expected_wheel} (expected) vs {diff.other_wheel}",
                *(f"  Only in expected wheel: {req}" for req in diff.expected_only),
                *(f"  Only in other wheel: {req}" for req in diff.other_only),
            ]
        )
    return "\n".join(lines)


def _report_record(report: Report) -> dict[str, object]:
    return {
        "schema_version": 1,
        "project": report.project,
        "version": report.version,
        "targets": report.targets,
        "structural_drift": report.structural_drift,
        "differences": [
            {
                "target": diff.target,
                "expected_wheel": diff.expected_wheel,
                "other_wheel": diff.other_wheel,
                "expected_only": diff.expected_only,
                "other_only": diff.other_only,
            }
            for diff in report.differences
        ],
    }


def _requests_json(argv: Sequence[str]) -> bool:
    return "--format=json" in argv or any(
        arg == "--format" and value == "json" for arg, value in pairwise(argv)
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command. Return its process exit code."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        args = _parser().parse_args(arguments)
        if args.command == "capture":
            target = capture_target(args.label, args.wheel, args.extra)
            record = {
                "label": target.label,
                "wheel": target.wheel,
                "environment": dict(target.environment),
                "extras": target.extras,
            }
            print(json.dumps({"version": 1, "targets": [record]}, indent=2, sort_keys=True))
            return 0
        targets = tuple(target for path in args.paths for target in load_targets(path))
        wheels = tuple(read_wheel(path) for path in args.wheels)
        report = compare(wheels, targets)
        if args.format == "json":
            print(json.dumps(_report_record(report), sort_keys=True))
        else:
            print(_render_text(report))
        return 1 if report.differences else 0
    except InputError as exc:
        if _requests_json(arguments):
            print(
                json.dumps({"schema_version": 1, "error": str(exc)}, sort_keys=True),
                file=sys.stderr,
            )
        else:
            print(f"wheel-consensus: {exc}", file=sys.stderr)
        return 2
