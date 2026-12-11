# Wheel Consensus

Check whether a universal locker would see different direct dependencies if it read a different wheel from the same release. Run the check after collecting your build matrix and before uploading the wheels.

uv documents that it assumes all wheels for a version on one index declare the same dependencies. Two published `nmslib 2.1.1` wheels show the consequence. If the Linux wheel supplies the metadata for the macOS CPython 3.5 target, the declared NumPy upper bound `<1.17` disappears. Borrowing metadata in the opposite direction adds that bound on Linux CPython 3.9. [uv resolver documentation](https://docs.astral.sh/uv/reference/internals/resolver/#metadata-consistency) · [Published wheel metadata in nmslib #558](https://github.com/nmslib/nmslib/issues/558)

## Quickstart

From the source checkout or unpacked source distribution, install into a Python 3.10+ environment. The example generator creates two small teaching wheels and two target profiles in a fresh directory.

```sh
python -m pip install .
python examples/make_demo.py demo
wheel-consensus check --targets demo/targets.json demo/demo_consensus-1.0-1-py3-none-any.whl demo/demo_consensus-1.0-2-py3-none-any.whl
```

The command exits **1** and identifies the Windows-only requirement that would be lost.

```text
demo-consensus 1.0 | 2 targets
The wheels contain differing dependency declarations.
Each comparison uses the same target environment for both wheels.
Target windows: demo_consensus-1.0-2-py3-none-any.whl (expected) vs demo_consensus-1.0-1-py3-none-any.whl
  Only in expected wheel: colorama>=0.4
```

## Use in release CI

On each supported target, run `capture` with the exact basename of the wheel that target will install. This records the target interpreter's PEP 508 environment. Repeat `--extra NAME` for the optional features your users select. Keep separate profiles for the base install and feature combinations you support.

```sh
wheel-consensus capture --label linux-py312 --wheel acme-1.0-cp312-cp312-manylinux2014_x86_64.whl > linux.json
```

Collect the profiles alongside the wheels. In the aggregation job, pass each target file and at least two wheels from one release. This POSIX example assumes both profiles have been collected.

```sh
wheel-consensus check --targets linux.json --targets windows.json --format json dist/*.whl
```

On PowerShell, pass the wheel paths explicitly or expand them with `(Get-ChildItem dist/*.whl).FullName`. A single JSON document can also contain multiple entries in its `targets` array.

| Exit | Meaning |
| --- | --- |
| 0 | The compared wheels give the same active declarations on every supplied target. |
| 1 | At least one target gets different declarations when a peer supplies the metadata. |
| 2 | An artifact, target profile, or invocation could not be assessed. |

The JSON report lists each target, its expected wheel, the peer wheel, and normalized clauses unique to each side. `expected_only` lists clauses lost when borrowing the peer's metadata. `other_only` lists clauses gained. `structural_drift` can be true with exit 0, for example when a differing requirement applies only to an untested platform. Invalid JSON-mode input produces one error object on stderr.

## Python API and comparison rules

```python
from pathlib import Path
from wheel_consensus import compare, load_targets, read_wheel

wheels = [read_wheel(path) for path in sorted(Path("demo").glob("*.whl"))]
report = compare(wheels, load_targets(Path("demo/targets.json")))
for finding in report.differences:
    print(finding.target, finding.expected_only, finding.other_only)
```

1. `read_wheel` reads the local archive's `METADATA` (up to 8 MiB), checks the filename and metadata identity, and parses `Requires-Dist`. It reads archives in place without importing their contents.
2. `load_targets` checks a versioned JSON document with a complete marker environment, artifact basename, label and selected extras. The caller selects compatible wheels for each target.
3. `compare` normalizes dependency names and extras, evaluates markers, and combines active specifiers for each dependency. It compares the expected wheel with every peer under the **same** target environment. Identical declaration sets share the evaluation work. The result retains direct URLs and preserves significant precision in compatible-release and wildcard specifiers.

The runtime dependency is `packaging` (26.4 or later within the supported range). The checker evaluates `extra == "name"` against all extras requested for that target, so a declaration can depend on two extras at once. Deprecated or undefined extra comparisons, including `extra != "name"`, produce an input error. [Dependency specifiers](https://packaging.python.org/en/latest/specifications/dependency-specifiers/)

Targets are explicit and checks run offline. The results cover direct declarations on the supplied profiles. Redundant specifiers can produce a finding even when the same versions would ultimately resolve. Transitive version selection, wheel-tag selection and confirmation that an application imports successfully require their own checks. Invalid input raises `InputError`.

## Reproducible comparison

These results come from one pair of published wheels and four labeled control pairs. Each pair was checked on two target profiles. The baseline reimplements Package Autopsy's pairwise comparison of raw `Requires-Dist` sets. The recorded run used CPython 3.12.14 on Linux x86-64 and `packaging` 26.4. [Baseline source](https://github.com/lupaxa-developers-toolbox/package-autopsy/blob/981f4bfce35edbda32167a16ee0cec2d0b9ccd8b/src/lupaxa/package_autopsy/diff.py#L46-L48) · [Raw results](benchmarks/results.json)

| Wheel pair | Raw declarations differ | Targets with different active clauses |
| --- | --- | --- |
| nmslib 2.1.1, published Linux and macOS wheels | Yes | Linux and macOS |
| Reordered headers, control | No | None |
| Equivalent requirement spelling, control | Yes | None |
| Requirement inactive on both targets, control | Yes | None |
| Windows-only dependency, control | Yes | Windows |

The raw comparison flagged four pairs. Checking the target environments narrowed that to two affected pairs and identified all three expected target differences. Running the published Package Autopsy 0.1.0 CLI independently confirmed the baseline’s added, removed and unchanged dependency lists for all five pairs. [Baseline cross-check](benchmarks/autopsy-results.json)

To reproduce from the checkout or unpacked sdist, run

```sh
python benchmarks/compare.py --cache .bench-cache --fetch
python benchmarks/compare.py --cache .bench-cache
```

The first run downloads missing wheels and checks their pinned hashes. The second runs from the cache. [Benchmark methodology](benchmarks/README.md) · [Contributing](CONTRIBUTING.md) · [Roadmap](roadmap_issues.md) · [MIT license](LICENSE)
