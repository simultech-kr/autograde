"""Exercise wheel integrity with synthetic Mach-O; no signing identity or macOS needed."""
from base64 import urlsafe_b64encode
import hashlib
from io import BytesIO
from pathlib import Path
import stat
from struct import pack
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.mac_trial_wheel import rewrite_wheel, verify_wheel
finally:
    sys.path.pop(0)


RECORD = "sample-1.dist-info/RECORD"
IMAGE = pack("<12I", 0xFEEDFACF, 0x0100000C, 0, 6, 1, 16, 0, 0, 0x24, 16, 15 << 16, 0)
FILES = {"a/driver,node": IMAGE, "a/b.so": IMAGE + b"another", "a/one.py": b"# untouched"}
NAME = "sample-1-py3-none-macosx_15_0_arm64.whl"


def row(name, data, algorithm="sha256"):
    digest = urlsafe_b64encode(hashlib.new(algorithm, data).digest()).decode().rstrip("=")
    return f'"{name}",{algorithm}={digest},{len(data)}\r\n'


def build(files=FILES, *, algorithm="sha256", alter=lambda rows: rows, extra=()):
    rows = [row(name, data, algorithm) for name, data in files.items()] + [RECORD + ",,\n"]
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.comment = b"release"
        archive.writestr("a/", b"")
        for name, data in files.items():
            info = ZipInfo(name, (2022, 1, 1, 2, 3, 4))
            info.external_attr = 0o100755 << 16
            info.compress_type = ZIP_DEFLATED
            info.comment = b"entry"
            info.extra = b"\xff\xff\x01\x00A"
            archive.writestr(info, data)
        for name, data in extra:
            archive.writestr(name, data)
        archive.writestr(RECORD, "".join(alter(rows)).encode())
    return output.getvalue()


@pytest.mark.parametrize("algorithm", ["sha256", "sha384", "sha512"])
def test_rewrite_preserves_metadata_and_untouched_record_lines(algorithm):
    original = build(algorithm=algorithm)
    calls = []

    def change(path, raw):
        calls.append((path, raw))
        return raw + b"updated" if path.endswith(",node") else raw

    rewritten = rewrite_wheel("wheels/" + NAME, original, change)
    assert calls == [("wheels/" + NAME + "!" + name, FILES[name]) for name in ("a/driver,node", "a/b.so")]
    verify_wheel(rewritten)
    with ZipFile(BytesIO(original)) as old, ZipFile(BytesIO(rewritten)) as new:
        assert old.comment == new.comment
        assert old.namelist() == new.namelist()
        for name in old.namelist():
            left, right = old.getinfo(name), new.getinfo(name)
            for attr in ("date_time", "external_attr", "comment", "extra", "compress_type"):
                assert getattr(left, attr) == getattr(right, attr)
            if name not in ("a/driver,node", RECORD):
                assert old.read(name) == new.read(name)
        assert new.read("a/driver,node") == IMAGE + b"updated"
        assert new.read(RECORD) == (
            row("a/driver,node", IMAGE + b"updated", algorithm).encode()
            + old.read(RECORD).split(b"\n", 1)[1]
        )


def test_pure_wheels_and_identity_transform_are_exact_pass_through():
    original = build()
    assert rewrite_wheel(NAME, original, lambda path, raw: raw) is original
    pure = build({"text.py": b"ok"}, extra=[(RECORD + ".jws", b"preserve")])
    assert rewrite_wheel(NAME, pure, lambda *_: pytest.fail("Unexpected native member")) is pure
    verify_wheel(pure)


@pytest.mark.parametrize("alter", [
    lambda r: r[1:], lambda r: r[:-1], lambda r: r + r[:1],
    lambda r: [r[0].replace("sha256=", "sha256=Z"), *r[1:]],
    lambda r: [*r[:2], row("a/one.py", b"wrong"), *r[3:]],
    lambda r: [*r[:2], row("a/one.py", FILES["a/one.py"], "sha1"), *r[3:]],
    lambda r: [r[0].rsplit(",", 1)[0] + ",1\n", *r[1:]],
    lambda r: [*r[:-1], RECORD + ",,0\n"],
    lambda r: r + ["missing,,\n"], lambda r: r + ["bad,csv\n"],
])
def test_invalid_record_fails_before_any_transform(alter):
    original = build(alter=alter)
    with pytest.raises(ValueError, match="RECORD"):
        rewrite_wheel(NAME, original, lambda *_: pytest.fail("Unverified input"))
    with pytest.raises(ValueError, match="RECORD"):
        verify_wheel(original)


@pytest.mark.parametrize("suffix", [".jws", ".p7s"])
def test_signed_native_rejected(suffix):
    data = build(extra=[(RECORD + suffix, b"signed")])
    with pytest.raises(ValueError, match="signed native"):
        rewrite_wheel(NAME, data, lambda *_: pytest.fail("Signed input"))


@pytest.mark.parametrize("path", [
    "/abs", "../name", "x/../y", "a//y", "a/./x", "a/b.so/file", "a/B.SO", "a/b.so/",
    "a\\b.so", "a/!hidden", "D:/x",
])
def test_unsafe_paths(path):
    with pytest.raises(ValueError, match="wheel|Wheel"):
        rewrite_wheel(NAME, build(extra=[(path, b"")]), lambda *_: pytest.fail("Unsafe path"))


def test_duplicate_links_and_corrupt_input():
    with pytest.warns(UserWarning, match="Duplicate"):
        duplicate = build(extra=[("a/b.so", b"duplicate")])
    link = ZipInfo("link")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    for data in (duplicate, build(extra=[(link, b"a/b.so")]), b"not a zip"):
        with pytest.raises(ValueError, match="wheel"):
            rewrite_wheel(NAME, data, lambda *_: pytest.fail("Invalid wheel"))


def test_requires_native_output_and_safe_container_name():
    original = build()
    with pytest.raises(ValueError, match="Mach-O"):
        rewrite_wheel(NAME, original, lambda *_: b"not code")
    with pytest.raises(ValueError, match="wheel name"):
        rewrite_wheel("wheels/../" + NAME, original, lambda *_: pytest.fail("Invalid path"))
