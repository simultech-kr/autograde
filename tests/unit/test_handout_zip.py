"""Standalone browser handout ZIP assembly, including independent extraction."""
from io import BytesIO
from pathlib import Path
import runpy
import shutil
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile
import zlib

import pytest


SOURCE = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester/handout_zip.py"
make_handouts = runpy.run_path(str(SOURCE))["make_handouts"]
PAGE = "Autograde-Python-Lab.html"


def test_ten_pages_share_one_raw_suffix_and_reproduce_exact_student_bytes(monkeypatch):
    prefixes = {f"실습-{i}": f"<html><h1>반복문 {i}회</h1>".encode() for i in range(1, 11)}
    suffix = b"<script>" + b"runtime();" * 60_000 + b"</script></html>"
    calls = []
    original = zlib.compressobj

    def count_streams(*args, **kwargs):
        calls.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(zlib, "compressobj", count_streams)
    common, parts = make_handouts(prefixes, suffix)
    assert len(calls) == 1 + len(prefixes)
    assert zlib.decompress(common, -zlib.MAX_WBITS) == suffix
    assert list(parts) == list(prefixes)
    assert (common, parts) == make_handouts(dict(reversed(prefixes.items())), suffix)
    for key, (before, after) in parts.items():
        actual = before + common + after
        expected = prefixes[key] + suffix
        with ZipFile(BytesIO(actual)) as archive:
            assert archive.namelist() == [PAGE]
            info = archive.getinfo(PAGE)
            assert info.compress_type == ZIP_DEFLATED
            assert info.date_time == (1980, 1, 1, 0, 0, 0)
            assert info.external_attr == 0o100644 << 16
            assert info.file_size == len(expected) and info.CRC == zlib.crc32(expected)
            assert archive.read(PAGE) == expected


def test_native_unzip_accepts_shared_stream_and_rejects_corruption(tmp_path):
    unzip = shutil.which("unzip")
    if not unzip:
        pytest.skip("No system unzip")
    prefixes = {"a": "<h1>과제 하나</h1>".encode()}
    suffix = "<p>공통 자료</p>".encode()
    common, parts = make_handouts(prefixes, suffix)
    path = tmp_path / "수업 실습.zip"
    before, after = parts["a"]
    path.write_bytes(before + common + after)
    assert subprocess.check_output([unzip, "-p", str(path), PAGE]) == prefixes["a"] + suffix
    path.write_bytes(before + bytes([common[0] ^ 1]) + common[1:] + after)
    assert subprocess.run([unzip, "-t", str(path)], capture_output=True).returncode != 0


def test_builder_rejects_a_corrupt_shared_payload_before_returning(monkeypatch):
    functions = make_handouts.__globals__
    original = functions["_deflate"]

    def wrong_payload(data, flush):
        return original(b"wrong" if flush == zlib.Z_FINISH else data, flush)

    monkeypatch.setitem(functions, "_deflate", wrong_payload)
    with pytest.raises(ValueError, match="student ZIP"):
        make_handouts({"01": b"begin"}, b"right")


@pytest.mark.parametrize("lessons,suffix", [
    ({}, b"end"), ({"x": b""}, b"end"), ({"": b"start"}, b"end"),
    ({"x": b"start"}, b""), ({"x": "text"}, b"end"), ({"x": b"start"}, "end"),
])
def test_invalid_inputs(lessons, suffix):
    with pytest.raises(ValueError):
        make_handouts(lessons, suffix)


def test_page_and_archive_size_limits_include_headers(monkeypatch):
    values = make_handouts.__globals__
    prefixes = {"a": b"123"}
    suffix = b"45"
    monkeypatch.setitem(values, "_MAX_PAGE", 5)
    with pytest.raises(ValueError, match="page exceeds"):
        make_handouts(prefixes, suffix + b"6")
    common, parts = make_handouts(prefixes, suffix)
    size = len(common) + sum(map(len, parts["a"]))
    monkeypatch.setitem(values, "_MAX_ZIP", size)
    assert make_handouts(prefixes, suffix) == (common, parts)
    monkeypatch.setitem(values, "_MAX_ZIP", size - 1)
    with pytest.raises(ValueError, match="ZIP exceeds"):
        make_handouts(prefixes, suffix)
