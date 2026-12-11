from __future__ import annotations

import json
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from zipfile import ZipFile

import pytest
from packaging.markers import default_environment

from wheel_consensus.cli import main
from wheel_consensus.targets import load_targets


def _wheel(directory: Path, tag: str, *requirements: str) -> Path:
    path = directory / f"example-1.0-py3-none-{tag}.whl"
    headers = ["Metadata-Version: 2.4", "Name: example", "Version: 1.0"]
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "example-1.0.dist-info/METADATA",
            "\n".join([*headers, *(f"Requires-Dist: {req}" for req in requirements), "", ""]),
        )
    return path


def _document(directory: Path, wheel: Path, platform: str = "linux") -> Path:
    path = directory / f"{platform}.json"
    target = {
        "label": f"release-{platform}",
        "wheel": wheel.name,
        "environment": dict(default_environment(), sys_platform=platform),
        "extras": [],
    }
    path.write_text(json.dumps({"version": 1, "targets": [target]}), encoding="utf-8")
    return path


def test_module_capture_is_directly_readable(tmp_path: Path) -> None:
    wheel = "example-1.0-py3-none-any.whl"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "wheel_consensus",
            "capture",
            "--label",
            "here",
            "--wheel",
            wheel,
            "--extra",
            "My_Extra",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert completed.stderr == ""
    path = tmp_path / "targets.json"
    path.write_text(completed.stdout, encoding="utf-8")
    (target,) = load_targets(path)
    assert (target.label, target.wheel, target.extras) == ("here", wheel, ("my-extra",))
    assert target.environment == default_environment()


def test_witnessed_difference_text_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    expected = _wheel(tmp_path, "linux_x86_64", "linuxdep>=1", "common")
    other = _wheel(tmp_path, "win_amd64", "windowsdep", "common")
    args = ["check", "--targets", str(_document(tmp_path, expected)), str(other), str(expected)]
    assert main(args) == 1
    output = capsys.readouterr()
    assert output.err == ""
    assert output.out.splitlines()[0].endswith(" | 1 target")
    assert f"Target release-linux: {expected.name} (expected) vs {other.name}" in output.out
    assert "Only in expected wheel: linuxdep>=1" in output.out
    assert "Only in other wheel: windowsdep" in output.out
    assert main([*args, "--format=json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report == {
        "schema_version": 1,
        "project": "example",
        "version": report["version"],
        "targets": ["release-linux"],
        "structural_drift": True,
        "differences": [
            {
                "target": "release-linux",
                "expected_wheel": expected.name,
                "other_wheel": other.name,
                "expected_only": ["linuxdep>=1"],
                "other_only": ["windowsdep"],
            }
        ],
    }
    assert report["version"] in {"1", "1.0"}


@pytest.mark.parametrize("peer_requirements", [[], ["optional; sys_platform == 'win32'"]])
def test_no_witness_on_supplied_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], peer_requirements: list[str]
) -> None:
    expected = _wheel(tmp_path, "linux_x86_64")
    other = _wheel(tmp_path, "win_amd64", *peer_requirements)
    assert (
        main(["check", "--targets", str(_document(tmp_path, expected)), str(expected), str(other)])
        == 0
    )
    output = capsys.readouterr()
    assert "No target-specific difference witnessed" in output.out
    assert ("differing dependency declarations" in output.out) == bool(peer_requirements)
    assert not output.err


@pytest.mark.parametrize(
    "args",
    [
        ["check", "--format", "json"],
        ["check", "--format=json", "--targets", "does-not-exist", "one.whl"],
    ],
)
def test_json_errors_are_one_record(capsys: pytest.CaptureFixture[str], args: list[str]) -> None:
    assert main(args) == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert len(output.err.splitlines()) == 1
    err = json.loads(output.err)
    assert err["schema_version"] == 1
    assert err["error"]


def test_capture_rejects_invalid_extra(capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        main(
            [
                "capture",
                "--wheel",
                "example-1.0-py3-none-any.whl",
                "--label",
                "here",
                "--extra",
                "!",
            ]
        )
        == 2
    )
    output = capsys.readouterr()
    assert output.out == ""
    assert "invalid extra" in output.err


def test_help_examples(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["check", "--help"])
    assert exc.value.code == 0
    assert "Exit codes:" in capsys.readouterr().out


def test_captures_from_two_runners(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    linux = _wheel(tmp_path, "linux_x86_64", "shared")
    windows = _wheel(tmp_path, "win_amd64", "shared")
    linux_file = _document(tmp_path, linux)
    windows_file = _document(tmp_path, windows, "win32")
    args = [
        "check",
        "--targets",
        str(windows_file),
        "--targets",
        str(linux_file),
        str(linux),
        str(windows),
    ]
    assert main(args) == 0
    assert capsys.readouterr().out.splitlines()[0].endswith(" | 2 targets")
    assert main([*args, "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["targets"] == ["release-linux", "release-win32"]
    assert main([*args, "--targets", str(linux_file), "--format=json"]) == 2
    assert "labels must be unique" in json.loads(capsys.readouterr().err)["error"]


def test_installed_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"wheel-consensus {version('wheel-consensus')}"


def test_version_in_uninstalled_source_tree(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def uninstalled(name: str) -> str:
        raise PackageNotFoundError(name)

    monkeypatch.setattr("wheel_consensus.cli.version", uninstalled)
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == "wheel-consensus (source checkout)"
