# Contributing

Wheel Consensus checks how reusing one wheel's dependency metadata changes the requirements seen by another wheel's target. Contributions are particularly welcome when they include a small case that a release engineer can reproduce offline.

## Set up a checkout

From the repository root, create and activate a virtual environment. On a POSIX shell, run

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
```

On Windows PowerShell, activate the environment with `.\.venv\Scripts\Activate.ps1` after creating it. Use the same install command.

## Report a comparison error

Identify the package and release, the wheel assigned to the target, the wheel supplying the comparison metadata, and any selected extras. Include the full marker environment, the relevant `Requires-Dist` lines from each wheel, and the active requirements you expected on that target. Provide a redistributable minimal fixture or the public wheel filenames and SHA-256 digests. Remove credentials and internal index addresses before sharing a report.

For security-sensitive reports, follow [SECURITY.md](SECURITY.md).

## Make a change

For a comparison rule, write a failing example and a control where the active declarations agree. Compute expected requirements from the marker expressions in the fixture. A test that derives its expected answer from the comparison function cannot catch a mistake in that function. For input handling, exercise the failure through the public API or CLI and verify that a maintainer can identify the affected input.

Put small, purpose-built wheels in test fixtures generated from readable definitions. Label generated examples as fixtures. If a change relies on a published artifact, record its source, version, wheel filename and SHA-256 digest in the reproduction. Keep the test suite runnable without fetching packages or executing code from the wheels under comparison.

Run the checks from the repository root in the activated environment.

```sh
ruff check .
ruff format --check .
mypy
pytest
python -m build
```

Use `ruff format .` to apply formatting. For changes to the comparison or output, include the exact command and a short before-and-after result in the pull request. State which Python and operating-system versions you tested. Available follow-up work is in [roadmap_issues.md](roadmap_issues.md).
