from __future__ import annotations

import codecs
import json
from pathlib import Path

import pytest
from packaging.markers import default_environment

from wheel_consensus.models import InputError
from wheel_consensus.targets import MAX_DOCUMENT_BYTES, capture_target, load_targets

WHEEL = "example-1.0-py3-none-any.whl"


def entry() -> dict[str, object]:
    return {
        "label": "local",
        "wheel": WHEEL,
        "environment": dict(default_environment()),
        "extras": [],
    }


def document(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def test_capture_and_load(tmp_path: Path) -> None:
    target = capture_target("local", WHEEL, ["foo_bar", "Debug"])
    assert target.extras == ("debug", "foo-bar")
    assert target.environment == default_environment()
    item = entry() | {"extras": ["foo.bar", "debug"]}
    assert load_targets(document(tmp_path / "targets.json", {"version": 1, "targets": [item]})) == (
        target,
    )


@pytest.mark.parametrize(
    ("prefix", "encoding"),
    [
        (codecs.BOM_UTF8, "utf-8"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    ],
)
def test_captures_with_unicode_bom(tmp_path: Path, prefix: bytes, encoding: str) -> None:
    path = tmp_path / "targets.json"
    doc = {"version": 1, "targets": [entry() | {"label": "Réseau"}]}
    path.write_bytes(prefix + json.dumps(doc, ensure_ascii=False).encode(encoding))
    (target,) = load_targets(path)
    assert target.label == "Réseau"


@pytest.mark.parametrize(
    ("value", "match"),
    [
        (False, "object"),
        ({"version": 1}, "missing"),
        ({"version": 1, "targets": [], "additional": 1}, "unknown"),
        ({"version": True, "targets": []}, "integer 1"),
        ({"version": 2, "targets": []}, "integer 1"),
        ({"version": 1, "targets": ""}, "nonempty JSON array"),
        ({"version": 1, "targets": []}, "nonempty JSON array"),
        ({"version": 1, "targets": [entry(), entry()]}, "unique"),
    ],
)
def test_bad_document(tmp_path: Path, value: object, match: str) -> None:
    with pytest.raises(InputError, match=match):
        load_targets(document(tmp_path / "targets.json", value))


@pytest.mark.parametrize(
    ("key", "value", "match"),
    [
        ("label", "", "nonempty"),
        ("label", "bad\nlabel", "non-printable"),
        ("wheel", "dir/" + WHEEL, "without a path"),
        ("wheel", "dir\\" + WHEEL, "without a path"),
        ("wheel", "invalid.whl", "invalid wheel filename"),
        ("environment", [], "JSON object"),
        ("environment", {"os_name": "posix"}, "missing fields"),
        ("environment", dict(default_environment(), extra=""), "unknown fields"),
        ("environment", dict(default_environment(), implementation_version="bad"), "valid version"),
        ("environment", dict(default_environment(), python_version=False), "string"),
        (
            "environment",
            dict(default_environment(), python_version="3.12", python_full_version="3.14.1"),
            "python_version",
        ),
        ("extras", "docs", "array"),
        ("extras", [33], "string"),
        ("extras", ["not an extra"], "invalid extra"),
        ("extras", ["foo_bar", "Foo-Bar"], "repeats"),
    ],
)
def test_invalid_entry(tmp_path: Path, key: str, value: object, match: str) -> None:
    item = entry() | {key: value}
    with pytest.raises(InputError, match=match):
        load_targets(document(tmp_path / "targets.json", {"version": 1, "targets": [item]}))


def test_unknown_platform_value_can_be_empty(tmp_path: Path) -> None:
    item = entry() | {"environment": dict(default_environment(), platform_release="")}
    path = document(tmp_path / "targets.json", {"version": 1, "targets": [item]})
    assert load_targets(path)[0].environment["platform_release"] == ""


@pytest.mark.parametrize(
    ("payload", "match"),
    [
        (b'{"version":1,"version":1}', "duplicate JSON field"),
        (b'{"version":1,"targets":[{"extras":[],"extras":[]}]}', "duplicate JSON field"),
        (b'{"version":1', "invalid targets file"),
        (b"\xff", "invalid targets file"),
        (codecs.BOM_UTF16_LE + b"{", "invalid targets file"),
        (b"[" * 2200 + b"]" * 2200, "invalid targets file|target document must be"),
        (b" " * (MAX_DOCUMENT_BYTES + 1), "exceeds"),
    ],
    ids=[
        "duplicate-top",
        "duplicate-nested",
        "truncated",
        "encoding",
        "broken-utf16",
        "nesting",
        "bytes",
    ],
)
def test_invalid_bytes(tmp_path: Path, payload: bytes, match: str) -> None:
    path = tmp_path / "targets.json"
    path.write_bytes(payload)
    with pytest.raises(InputError, match=match):
        load_targets(path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="regular targets file"):
        load_targets(tmp_path / "missing")


def test_unreadable_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "targets.json"
    path.touch()

    def denied(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "open", denied)
    with pytest.raises(InputError, match="cannot read targets file"):
        load_targets(path)
