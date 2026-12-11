# Comparing raw and target-specific wheel dependencies

From the source checkout, with Wheel Consensus installed into the active Python environment, run

```sh
python benchmarks/compare.py --cache .bench-cache --fetch
python benchmarks/compare.py --cache .bench-cache
```

The first command downloads two pinned public wheels if absent. Both runs verify the archive sizes and SHA-256 hashes. The second runs entirely from the cache. The harness reads metadata, generates four small control pairs in a temporary directory, and executes the installed CLI as a subprocess for each pair. Any unexpected CLI exit status, target, directional dependency clause, or baseline pair outcome fails the run. The program prints its results as JSON. [Recorded run](results.json)

The baseline reimplements the dependency-set operation in Package Autopsy. It compares the two sets of raw `Requires-Dist` strings, ignoring header order, and reports a change when they differ. Package Autopsy also performs other analyses outside the scope of this comparison. Its raw-diff result has no target dimension. [Pinned implementation, lines 46–48](https://github.com/lupaxa-developers-toolbox/package-autopsy/blob/981f4bfce35edbda32167a16ee0cec2d0b9ccd8b/src/lupaxa/package_autopsy/diff.py#L46-L48)

The published Package Autopsy 0.1.0 CLI independently produced the same added, removed and unchanged dependency strings for all five pairs. To repeat this optional check, use Python 3.11+ for Package Autopsy and the cache populated above. On Windows, point `--executable` to the environment’s `Scripts/package-autopsy.exe`. [Captured CLI dependency reports](autopsy-results.json) · [Package Autopsy release](https://pypi.org/project/lupaxa-package-autopsy/0.1.0/)

```sh
python -m venv .autopsy-env
.autopsy-env/bin/python -m pip install lupaxa-package-autopsy==0.1.0
python benchmarks/check_autopsy.py --cache .bench-cache --executable .autopsy-env/bin/package-autopsy
```

| Input | Expected affected targets | Basis |
| --- | --- | --- |
| Published nmslib 2.1.1 pair | Both | The CPython 3.5 macOS wheel declares a NumPy bound below 1.17 unconditionally. The CPython 3.9 Linux wheel applies that upper bound only on Python 2.7. Reusing peer metadata drops the upper bound on the macOS target and adds it on the Linux target. |
| Reordered declarations, synthetic | None | Both wheels require `alpha` and `beta`. |
| Equivalent spelling, synthetic | None | `Demo_Pkg>=1` and `demo-pkg >= 1` express the same requirement. |
| Inactive marker, synthetic | None | Only one wheel declares `legacy` for Python below 3. Both targets use CPython 3.11.9. |
| Windows-only dependency, synthetic | Windows | Only the Windows-bound wheel declares `colorama>=0.4` with a Windows marker. The marker evaluates false on Linux. |

The nmslib oracle follows the public wheel declarations cited in the upstream report. The marker environments are explicitly constructed examples for the declared Python versions and platforms. They describe comparison targets independently of the Linux host that ran the benchmark. [Upstream report](https://github.com/nmslib/nmslib/issues/558) · [PyPI artifact records](https://pypi.org/pypi/nmslib/2.1.1/json)

The measured outcome is a release checker's ability to identify the affected targets and clauses on these five pairs. A raw-set change is correct for a declaration diff. Treating that signal as a release failure for this target-specific policy would also flag the equivalent-spelling and inactive-marker controls. The data supports fixture-specific compatibility claims. Timing, prevalence across PyPI and end-user installation outcomes are outside this measurement.
