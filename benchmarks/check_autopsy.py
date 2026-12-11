"""Check the benchmark's raw-set baseline against the published Package Autopsy CLI."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from compare import cases, raw_requirements


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", default="package-autopsy", help="Package Autopsy 0.1.0 CLI")
    parser.add_argument("--cache", type=Path, required=True, help="populated benchmark wheel cache")
    args = parser.parse_args()
    version = subprocess.check_output([args.executable, "--version"], text=True).strip()
    if version != "package-autopsy 0.1.0":
        raise SystemExit(f"Expected package-autopsy 0.1.0, got {version!r}")
    rows = []
    with tempfile.TemporaryDirectory() as directory:
        for case in cases(Path(directory), args.cache.resolve(), fetch=False):
            output = subprocess.check_output(
                [args.executable, "--json", "compare", str(case.left), str(case.right)], text=True
            )
            observed = json.loads(output)["dependencies"]
            left = raw_requirements(case.left)
            right = raw_requirements(case.right)
            expected = {
                "added": sorted(right - left),
                "removed": sorted(left - right),
                "unchanged": sorted(left & right),
            }
            if observed != expected:
                raise SystemExit(f"{case.name}: baseline mismatch: {observed!r} != {expected!r}")
            rows.append({"case": case.name, "dependencies": observed})
    print(json.dumps({"cli_version": version, "cases": rows}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
