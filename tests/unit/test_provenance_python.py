"""Check the pinned release inputs and distinguish evidence of linking from approval."""
from io import BytesIO
import json
import os
from pathlib import Path
from struct import pack_into
import sys
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("The offline server release desk uses POSIX", allow_module_level=True)

from scripts.portal_provenance import python_packages as audit


ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs/testing/assets/provenance56/python/report.json"
MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
CACHE = Path(os.environ.get("AUTOGRADE_PROVENANCE_PYTHON", ROOT / "build/provenance56/python")).resolve()


def zipped(**items):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for path, data in items.items():
            z.writestr(path, data)
    return stream.getvalue()


def test_license_fingerprint_excludes_only_marker_spacing_and_header():
    body = b"Copyright (c) Author\nRedistribution and use in source and binary forms\n  * one\n  * two\nend"
    sample = body.replace(b"Author", b"<name>").replace(b"  * ", b"1. ", 1).replace(b"  * ", b"2. ")
    assert audit._bsd(body, sample) == audit._bsd(body.replace(b"one", b"one   "), sample)
    for bad in (body + b" extra", body.replace(b"  * two\n", b""), body.replace(b"one", b"three"),
                body.replace(b"Copyright", b"Statement"), body.replace(b"end", b"")):
        with pytest.raises(ValueError):
            audit._bsd(bad, sample)


@pytest.mark.parametrize("suffix", ["", "body", "bad-pin", "repeat"])
def test_notice_origin_binds_bytes_path_and_first_line(suffix):
    member = "module.dist-info/licenses/LICENSE"
    original = b"NOTICE\n"
    wheel = zipped(**{member: original})
    delivered = b"note\nnotices/" + audit.digest(original).encode() + b".txt\n" + original
    bad = {"body": delivered[:-2], "bad-pin": delivered.replace(b"notices/", b"unknown/"),
           "repeat": delivered * 2}
    if suffix:
        with pytest.raises(ValueError):
            audit._notice_lines(wheel, bad[suffix])
    else:
        assert audit._notice_lines(wheel, delivered) == {member: 3}


@pytest.mark.parametrize("bad", ["notice", "inner", "digest", "size", "none"])
def test_classroom_receipt_rechecked_against_actual_inner_server(tmp_path, bad):
    folder = tmp_path.resolve() / f"Autograde-Classroom-{audit.VERSION}"
    folder.mkdir()
    name = "test-only.zip"
    data = zipped(**{"server/inner.zip": b"payload", "server/NOTICES.txt": b"text"})
    (folder / name).write_bytes(data)
    receipt = {"name": name, "sha256": audit.digest(data), "size": len(data)}
    if bad in {"digest", "size"}:
        receipt["size" if bad == "size" else "sha256"] = None
    args = (tmp_path.resolve(), receipt, "inner.zip", audit.digest(b"other" if bad == "inner" else b"payload"),
            b"OTHER" if bad == "notice" else b"text")
    if bad == "none":
        assert audit._carrier(*args)["path"] == "server/NOTICES.txt"
    else:
        with pytest.raises(ValueError):
            audit._carrier(*args)


def test_cache_rejects_altered_source_and_alias(tmp_path):
    src = tmp_path.resolve() / "comparison.tar.gz"
    src.write_bytes(b"original")
    pin = audit.digest(src.read_bytes())
    assert audit._source(src, pin) == b"original"
    link = src.with_suffix(".alias")
    link.symlink_to(src)
    with pytest.raises(ValueError):
        audit._source(link, pin)
    src.write_bytes(b"or1ginal")
    with pytest.raises(ValueError, match="지문"):
        audit._source(src, pin)


@pytest.mark.parametrize("broken", [False, True])
def test_fetch_only_publishes_complete_cache(tmp_path, monkeypatch, broken):
    def download(argv, **kwargs):
        assert argv[:4] == ["/usr/bin/curl", "--disable", "--proto", "=https"]
        assert "--location" not in argv
        return b"wrong" if broken and argv[-1].endswith("/two") else argv[-1].encode()

    urls = {"one": "https://example.invalid/one", "two": "https://example.invalid/two"}
    monkeypatch.setattr(audit, "INPUTS", {k: (v, audit.digest(v.encode())) for k, v in urls.items()})
    monkeypatch.setattr(audit.subprocess, "check_output", download)
    target = tmp_path.resolve() / "new-cache"
    if broken:
        with pytest.raises(ValueError, match="지문"):
            audit.fetch(target)
        assert not target.exists()
    else:
        assert len(audit.fetch(target)) == 2
        assert {f.name: f.read_text() for f in target.iterdir()} == urls
        with pytest.raises(ValueError):
            audit.fetch(target)


def test_probe_uses_only_system_metadata_and_does_not_guess_source_version(monkeypatch):
    monkeypatch.setattr(audit.sys, "platform", "darwin")
    results = {
        ("/usr/bin/xcrun", "dyld_info", "-load_commands", audit.LIBFFI): (
            '/usr/lib/libffi.dylib [arm64e]:\ncmd: LC_ID_DYLIB\ncmdsize: 0x30\n'
            'name: "/usr/lib/libffi.dylib"\ncur-vers: 39.5\ncompat-vers: 1.0'),
        ("/usr/bin/sw_vers", "-productVersion"): "15.2",
    }
    monkeypatch.setattr(audit.subprocess, "check_output", lambda argv, **kwargs: results[argv])
    data = audit.mac_probe()
    assert data["dylib_current"] == "39.5" and data["upstream_version"] is None
    assert not data["wheel_executed"]


def mach_example():
    # One library, one __text section, one imported and one locally defined label.
    data = bytearray(360)
    data[:8] = bytes.fromhex("cffaedfe0c000001")
    pack_into("<III", data, 16, 3, 48 + 152 + 24, 0x80)
    pack_into("<IIIIII", data, 32, 12, 48, 24, 0, 40 << 16, 1 << 16)
    data[56:78] = b"/usr/lib/libffi.dylib\0"
    pack_into("<II", data, 80, 0x19, 152)
    pack_into("<I", data, 144, 1)
    pack_into("<16s16s", data, 152, b"__text", b"__TEXT")
    pack_into("<IIIIII", data, 232, 2, 24, 256, 2, 288, 72)
    pack_into("<IBBHQ", data, 256, 1, 1, 0, 1 << 8, 0)
    pack_into("<IBBHQ", data, 272, 11, 0x0f, 1, 0, 1)
    pack_into("<72s", data, 288, b"\0_ffi_call\0_Local\0")
    return bytes(data)


def test_mach_import_is_resolved_to_a_real_load_command():
    direct, defined, imports, _ = audit._mach(mach_example())
    assert direct == [audit.LIBFFI]
    assert defined == {"Local"}
    assert imports == {"ffi_call": (audit.LIBFFI, 40 << 16, 1 << 16)}


@pytest.mark.parametrize("offset,fmt,value", [(24, "<I", 0), (262, "<H", 2 << 8),
                                              (256, "<I", 144), (244, "<I", 1000)])
def test_reject_inconsistent_mach_ordinal_and_member_bounds(offset, fmt, value):
    image = bytearray(mach_example())
    pack_into(fmt, image, offset, value)
    with pytest.raises(ValueError):
        audit._mach(bytes(image))


@pytest.mark.parametrize("cpu,machine", [("ubuntu-amd64", 62), ("ubuntu-arm64", 183)])
def test_elf_label_from_data_only_cannot_count_as_a_definition(cpu, machine):
    image = bytearray(672)
    image[:7] = b"\x7fELF\x02\x01\x01"
    pack_into("<HH", image, 16, 3, machine)
    pack_into("<Q", image, 40, 64)
    pack_into("<HH", image, 58, 64, 6)
    for i, (kind, pos, size, stride) in enumerate(((3, 464, 48, 0), (6, 512, 32, 16), (11, 544, 24, 24),
                                                  (2, 568, 24, 24), (1, 592, 8, 0)), 1):
        pack_into("<IIQQQQIIQQ", image, 64 + i * 64, 0, kind, 0, 0, pos, size, 1, 0, 0, stride)
    pack_into("<48s", image, 464, b"\0libc.so.6\0Example\0")
    pack_into("<qQ", image, 512, 1, 1)
    pack_into("<IBBHQQ", image, 568, 11, 0x12, 0, 5, 0, 4)
    assert not audit._elf(bytes(image), cpu)[1]
    pack_into("<Q", image, 64 + 5*64 + 8, 4)
    assert audit._elf(bytes(image), cpu)[1] == {"Example"}
    pack_into("<Q", image, 568 + 16, 0)
    assert not audit._elf(bytes(image), cpu)[1]


@pytest.mark.parametrize("number", [56, 57, 58, 59])
def test_report_coverage_and_technical_limitations(number):
    spec, pin = audit.scope.selected(number)
    result = json.loads((REPORT.parents[2] / f"provenance{number}/python/report.json").read_bytes())
    assert result["index_sha256"] == pin and result["release"] == spec.VERSION
    assert result["production_approved"] is result["redistribution_approved"] is result["license_review_complete"] is False
    evidence = {row["id"]: row["evidence"] for row in result["cases"]}
    assert len(evidence) == 7 and sum(len(e["targets"]) for e in evidence.values()) == 15
    assert all(row["remaining"] and row["checks"] and row["sources"] for row in result["cases"])
    for data in evidence.values():
        assert sorted(data["delivery_notices"]) == sorted(data["targets"])
        for entry in data["delivery_notices"].values():
            assert entry["classroom"]["path"] == "server/NOTICES.txt"
            assert entry["sha256"] == spec.DELIVERIES[entry["file"]]
            assert len(entry["notice_first_line"]) == len(data["license_files"])
    assert evidence["component-0252"]["preserved_module_notice_headers"] == 131
    for item in evidence.values():
        if item["wheel"].startswith("wheels/cffi-"):
            assert item["native"]["upstream_libffi_version"] is None
        if item["wheel"].startswith("wheels/cryptography-"):
            by_scope = item["native"]["rust_name_evidence"]
            assert len(by_scope["excluded"]["no_marker"]) == 7
            assert len(by_scope["required"]["marker"]) in {18, 19}


@pytest.mark.parametrize("number", [56, 57, 58, 59])
def test_source_and_release_direct_comparison_when_installer_archives_present(number):
    if not (MEDIA / f"Autograde-Sources-R10.49.{number}").is_dir() or not CACHE.is_dir():
        pytest.skip("Requires twelve installation archives, sources index and six public reference files")
    data = (REPORT.parents[2] / f"provenance{number}/python/report.json").read_bytes()
    assert audit.compare(MEDIA, CACHE, number=number) == json.loads(data)
