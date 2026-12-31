"""Pinned ARM64 source comparisons, with no import of packages under review."""
import json
import os
from pathlib import Path
from struct import pack_into

import pytest

from scripts.portal_followup import arm_wheels as arm


ROOT = Path(__file__).resolve().parents[2]
MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
CACHE = Path(os.environ.get("AUTOGRADE_FOLLOWUP_CACHE", ROOT / "build/sources53")).resolve()


def _example():
    data = bytearray(448)
    data[:7] = b"\x7fELF\x02\x01\x01"
    data[16:20] = b"\x03\0\xb7\0"
    pack_into("<Q", data, 40, 64)
    pack_into("<HH", data, 58, 64, 4)
    for idx, (kind, offset, size, stride) in enumerate([(3, 320, 40, 0), (6, 360, 32, 16), (11, 392, 24, 24)], 1):
        pack_into("<IIQQQQIIQQ", data, 64 + 64 * idx, 0, kind, 0, 0, offset, size, 1, 0, 0, stride)
    names = b"\0libc.so.6\0cffistatic_ffi_call\0"
    data[320:320 + len(names)] = names
    pack_into("<qQ", data, 360, 1, 1)
    pack_into("<IBBHQQ", data, 392, 11, 0x12, 0, 1, 0, 4)
    return data


def test_build_label_must_be_defined_not_just_text():
    binary = _example()
    assert arm._elf(binary) == dict(format="ELF64 AArch64", dt_needed=["libc.so.6"], defined_cffi_workflow_label=True)
    pack_into("<H", binary, 398, 0)
    assert not arm._elf(binary)["defined_cffi_workflow_label"]


@pytest.mark.parametrize("offset,value", [(0, 0), (18, 0x3e), (40, 250), (58, 56), (60, 0), (192+40, 4), (192+56, 0)])
def test_wrong_platform_or_invalid_elf_offsets_refused(offset, value):
    binary = _example()
    binary[offset] = value
    with pytest.raises(ValueError):
        arm._elf(binary)


def test_changed_source_refused_before_archive_is_opened(tmp_path):
    cache = tmp_path.resolve()
    folder = cache / "arm-wheels"
    folder.mkdir()
    for name in arm.INPUTS:
        (folder / name).write_bytes(b"incorrect data")
    with pytest.raises(ValueError, match="원본 지문"):
        arm.collect(cache / "no-media", cache)


@pytest.fixture(scope="module")
def records():
    if not (MEDIA / arm.REVIEW / (arm.REVIEW + ".zip")).is_file() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("R10.49.53 server and review kits are required")
    if not (CACHE / "arm-wheels").is_dir() and "AUTOGRADE_FOLLOWUP_CACHE" not in os.environ:
        pytest.skip("Supply the four pre-pinned sources in AUTOGRADE_FOLLOWUP_CACHE/arm-wheels")
    return arm.collect(MEDIA, CACHE)


def test_measured_both_editions_and_each_notice(records):
    rows, files = records
    assert len(rows) == 2 and sum(len(row["proof"]) for row in rows) == len(files) == 4
    listing = "".join(f"{arm.digest(files[path])}  {path}\n" for path in sorted(files))
    assert arm.digest(listing.encode()) == "f351425d02d6e94debbbfce75fb856379ee5008c2ad55e664915cbf964fb41e6"
    for row in rows:
        assert set(row) == {"id", "title", "summary", "remaining", "proof", "checks"}
        report, text = [files[p] for p in row["proof"]]
        parsed = json.loads(report)
        assert parsed["id"] == row["id"] == "file-" + arm.EXPECTED[row["title"]][1]
        assert len(parsed["installer_archives"]) == 2
        assert parsed["release"] == "R10.49.53" and parsed["review_sha256"] == arm.REVIEW_SHA256
        assert not any(parsed[k] for k in ("linked_set_confirmed", "producer_build_attested",
                                           "license_review_complete", "redistribution_approved"))
        assert b"file:///" not in report and b"/Users/" not in report and b"/__w/" not in report
        assert all(tag.endswith("_aarch64") for tag in parsed["details"]["tags"])
        sections = text.split(b"\n=== ")[1:]
        assert len(sections) == len(parsed["notice_sha256"])
        for block in sections:
            header, body = block.split(b" ===\n", 1)
            label, name, pin = header.decode().split(" · ")
            assert name in parsed["notice_sha256"]
            assert (label == "wheel 동봉") == (name in parsed["details"]["bundled_notices"])
            assert pin == "SHA-256 " + parsed["notice_sha256"][name]
            assert arm.digest(body.removesuffix(b"\n")) == parsed["notice_sha256"][name]


def test_arm_specific_libffi_sources_and_exact_record(records):
    _, files = records
    data = json.loads(files["arm-wheels/cffi.json"])
    assert len(data["details"]["matched_sdist_members"]) == 26
    assert data["details"]["record_verified_files"] == 30
    assert data["details"]["native"]["defined_cffi_workflow_label"]
    assert data["comparison"]["actual_libffi_version"] is None
    assert data["comparison"]["comparison_version"] == "3.4.6"
    names = set(data["notice_sha256"])
    assert len(names) == 19 and not any("x86" in k or "win64" in k for k in names)
    assert {k.rsplit("/", 1)[1] for k in names if "/aarch64/" in k} == {"ffi.c", "sysv.S", "internal.h", "ffitarget.h"}


def test_supplier_rows_bound_to_arm64_source_and_scope(records):
    _, files = records
    data = json.loads(files["arm-wheels/cryptography.json"])
    comparison = data["comparison"]
    assert len(data["details"]["matched_sdist_members"]) == 115
    assert data["details"]["record_verified_files"] == 119
    assert len(data["notice_sha256"]) == 65 and len(data["details"]["bundled_notices"]) == 3
    assert comparison["declared_build"]["build:architecture"] == "aarch64"
    assert comparison["scope"] == dict(required=33, excluded=7, unspecified=1)
    assert comparison["cargo_lock_entries"] == 40 and len(comparison["declarations"]) == 41
    assert all(r["notices"] and set(r["notices"]) <= data["notice_sha256"].keys()
               for r in comparison["declarations"])


@pytest.mark.parametrize("key", list(arm.INPUTS))
def test_each_changed_input_fails_closed(records, key, tmp_path):
    target = tmp_path.resolve() / "arm-wheels"
    target.mkdir()
    for path in arm.INPUTS:
        raw = (CACHE / "arm-wheels" / path).read_bytes()
        (target / path).write_bytes(raw if path != key else raw[:-1] + bytes([raw[-1] ^ 1]))
    with pytest.raises(ValueError, match="원본 지문"):
        arm.collect(MEDIA, target.parent)


def test_cross_arch_or_incomplete_wheel_reference_is_rejected(records, monkeypatch):
    name, (version, _, count) = next(iter(arm.EXPECTED.items()))
    monkeypatch.setitem(arm.EXPECTED, name, (version, "0"*64, count))
    with pytest.raises(ValueError, match="ARM64 wheel"):
        arm.collect(MEDIA, CACHE)


def test_arm64_wheels_54_rebind_installer_and_review():
    release = arm.for_number(54)
    if not (MEDIA / release.review / (release.review + ".zip")).is_file():
        pytest.skip("Supply the R10.49.54 installation and review archives")
    if not (CACHE / "arm-wheels").is_dir() and "AUTOGRADE_FOLLOWUP_CACHE" not in os.environ:
        pytest.skip("Supply the four pinned wheel source archives")
    rows, files = arm.collect(MEDIA, CACHE, number=54)
    pins = {n: d for n, d in arm.catalog.expected(54).items() if n.endswith("-ubuntu-arm64.zip")}
    assert len(pins) == 2 and len(rows) == 2 and len(files) == 4
    for row in rows:
        data = json.loads(files[row["proof"][0]])
        assert data["release"] == "R10.49.54" and data["review_sha256"] == release.review_sha256 != arm.REVIEW_SHA256
        assert {n: v["sha256"] for n, v in data["installer_archives"].items()} == pins
        assert data["wheel_sha256"] == arm.EXPECTED[row["title"]][1]
        assert data["license_review_complete"] is False and data["redistribution_approved"] is False


def test_arm64_wheels_wrong_release_rejected_before_io(tmp_path):
    with pytest.raises(ValueError):
        arm.collect(tmp_path, tmp_path, number=52)
