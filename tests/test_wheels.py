from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

from wheel_consensus.models import InputError, Wheel
from wheel_consensus.wheels import read_wheel

FILENAME = "example_pkg-1.0-py3-none-any.whl"
DIRECTORY = "example_pkg-1.0.dist-info"
HEADERS = b"Metadata-Version: 2.4\nName: Example.Pkg\nVersion: 1.0\n"


def write_wheel(
    tmp_path: Path,
    data: bytes = HEADERS,
    *,
    filename: str = FILENAME,
    directory: str = DIRECTORY,
    other_members: tuple[str, ...] = (),
) -> Path:
    path = tmp_path / filename
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(f"{directory}/METADATA", data)
        for member in other_members:
            info = ZipInfo(member)
            # ZipInfo normalizes backslashes on Windows. Preserve the test's exact ZIP member name.
            info.filename = member
            archive.writestr(info, b"", compress_type=ZIP_DEFLATED)
    return path


def test_reads_only_root_metadata_and_preserves_raw_declarations(tmp_path: Path) -> None:
    data = HEADERS + (
        b"requires-dist: requests[security] (>=2)\r\n"
        b' ; python_version < "3.12"\r\n'
        b"Requires-Dist: Thing @ https://example.org/Thing.whl\n"
        b"Requires-Dist: Thing @ https://example.org/Thing.whl\n"
        b"Summary: caf\xc3\xa9\n\nRequires-Dist: appears-only-in-description\n"
    )
    path = write_wheel(
        tmp_path,
        data,
        other_members=(f"{DIRECTORY}/", "pkg/_vendor/other-7.dist-info/METADATA"),
    )
    assert read_wheel(path) == Wheel(
        FILENAME,
        "example-pkg",
        "1.0",
        (
            'requests[security] (>=2) ; python_version < "3.12"',
            "Thing @ https://example.org/Thing.whl",
            "Thing @ https://example.org/Thing.whl",
        ),
    )


def test_legacy_case_punctuation_and_equivalent_versions(tmp_path: Path) -> None:
    wheel = read_wheel(
        write_wheel(
            tmp_path,
            b"Metadata-Version: 1.1\nName: example-pkg\nVersion: 01.0.0\n",
            filename="Example.Pkg-1.0-2build-py2.py3-none-any.whl",
            directory="Example_Pkg-1.0.0.dist-info",
        )
    )
    assert (wheel.name, wheel.version, wheel.requirements) == ("example-pkg", "1.0", ())


@pytest.mark.parametrize("version", ["1.2", "2.1", "2.2", "2.3", "2.4", "2.5", "2.6"])
def test_supported_metadata_versions(tmp_path: Path, version: str) -> None:
    headers = HEADERS.replace(b"2.4", version.encode())
    wheel = read_wheel(write_wheel(tmp_path, headers + b"Requires-Dist: pkg (>1)\n"))
    assert wheel.requirements == ("pkg (>1)",)


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        (b"Version: 1\nName: example-pkg", "exactly one metadata-version"),
        (b"Metadata-Version: 2.4\nVersion: 1", "exactly one name"),
        (b"Metadata-Version: 2.4\nName: example-pkg", "exactly one version"),
        (HEADERS + b"nAmE: Example.Pkg", "exactly one name"),
        (HEADERS + b"Version: 1.0", "exactly one version"),
        (HEADERS + b"Metadata-Version: 2.4", "exactly one metadata-version"),
        (HEADERS.replace(b"2.4", b"3.0"), "unsupported Metadata-Version"),
        (HEADERS.replace(b"2.4", b"1.0"), "unsupported Metadata-Version"),
        (HEADERS.replace(b"2.4", b"2.0"), "unsupported Metadata-Version"),
        (HEADERS.replace(b"2.4", b"1.1") + b"Requires-Dist: requests", "1.2 or later"),
        (HEADERS.replace(b"Example.Pkg", b"other"), "METADATA identity"),
        (HEADERS.replace(b"1.0", b"1.2"), "METADATA identity"),
        (HEADERS.replace(b"1.0", b"??"), "Invalid version"),
        (HEADERS.replace(b"Example.Pkg", b"!!"), "name"),
        (HEADERS + b"Requires-Dist: foo >= ", "invalid Requires-Dist"),
        (HEADERS + b"Requires-Dist:", "invalid Requires-Dist"),
        (HEADERS + b"invalid header\nRequires-Dist: foo", "malformed METADATA headers"),
        (b"From someone\n" + HEADERS, "malformed METADATA headers"),
        (HEADERS + b"Summary: \xff", "utf-8"),
    ],
)
def test_invalid_metadata(tmp_path: Path, headers: bytes, expected: str) -> None:
    with pytest.raises(InputError, match=expected) as failure:
        read_wheel(write_wheel(tmp_path, headers))
    assert FILENAME in str(failure.value)


@pytest.mark.parametrize(
    "directory",
    ["another-1.0.dist-info", "Example_Pkg-4.dist-info", "vended/example_pkg-1.0.dist-info"],
)
def test_wrong_archive_identity(tmp_path: Path, directory: str) -> None:
    with pytest.raises(InputError):
        read_wheel(write_wheel(tmp_path, directory=directory))


def test_duplicate_metadata(tmp_path: Path) -> None:
    with pytest.warns(UserWarning, match="Duplicate name"):
        path = write_wheel(tmp_path, other_members=(f"{DIRECTORY}/METADATA",))
    with pytest.raises(InputError, match="exactly one"):
        read_wheel(path)


@pytest.mark.parametrize(
    "member",
    [
        "another-1.dist-info/WHEEL",
        DIRECTORY,
        f"{DIRECTORY}/METADATA/",
        f"{DIRECTORY}/METADATA/unexpected",
        "../file",
        "./file",
        "/file",
        "C:/file",
        "folder\\file",
        "folder//file",
    ],
)
def test_invalid_or_ambiguous_archive_paths(tmp_path: Path, member: str) -> None:
    with pytest.raises(InputError):
        read_wheel(write_wheel(tmp_path, other_members=(member,)))


def test_fails_with_missing_metadata(tmp_path: Path) -> None:
    path = tmp_path / FILENAME
    with ZipFile(path, "w") as archive:
        archive.writestr(f"{DIRECTORY}/WHEEL", b"")
    with pytest.raises(InputError, match="exactly one"):
        read_wheel(path)


def test_damaged_metadata_member(tmp_path: Path) -> None:
    path = tmp_path / FILENAME
    with ZipFile(path, "w") as archive:
        archive.writestr(f"{DIRECTORY}/METADATA", HEADERS)
    path.write_bytes(path.read_bytes().replace(b"Version: 1.0", b"Version: 1.1"))
    with pytest.raises(InputError, match="cannot read METADATA"):
        read_wheel(path)


@pytest.mark.parametrize("filename", ["archive.zip", "demo-bad-py3-none-any.whl", "bogus.whl"])
def test_rejects_invalid_wheel_filenames(tmp_path: Path, filename: str) -> None:
    with pytest.raises(InputError):
        read_wheel(write_wheel(tmp_path, filename=filename))


def test_invalid_wheel_tag(tmp_path: Path) -> None:
    with pytest.raises(InputError):
        read_wheel(write_wheel(tmp_path, filename="demo-1-py3-no!ne-any.whl"))


def test_missing_file_directory_and_invalid_zip(tmp_path: Path) -> None:
    path = tmp_path / FILENAME
    with pytest.raises(InputError, match="local regular file"):
        read_wheel(path)
    path.write_bytes(b"not a ZIP archive")
    with pytest.raises(InputError, match="zip file"):
        read_wheel(path)
    directory = tmp_path / "directory-py3-none-any"
    directory.mkdir()
    bad = directory / FILENAME
    bad.mkdir()
    with pytest.raises(InputError, match="local regular file"):
        read_wheel(bad)


def test_size_limit_uses_uncompressed_size(tmp_path: Path) -> None:
    data = HEADERS + b"\n" + b"x" * (8 * 1024 * 1024)
    path = write_wheel(tmp_path, data)
    assert path.stat().st_size < len(data)
    with pytest.raises(InputError, match="8 MiB"):
        read_wheel(path)
