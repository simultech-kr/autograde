"""Offline checks for the operator dependency review and its coverage boundaries."""
from base64 import b64encode
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

from scripts import build_portal_inventory as review


def test_operator_and_reference_have_independent_pins():
    assert review.INPUTS[review.receiving.OPERATOR][2:] == (
        41490536, "fd97d4e7f2dd617889585a7089e9a28f49c371173a8f731c33804ce22adcf869")
    assert review.INPUTS[review.REFERENCE][2:] == (
        3328714, "35828c0bb10a5d6b9d4915f9d8ed7f7edcb6decf6a5c1e7d38314d666607dd20")
    assert review.baseline.REFERENCE == "2fed9660006d6b55ec001e0a940590e4f6c9ffb8fd85db2b8d983f83dff83f4e"


@pytest.mark.parametrize("name", list(review.INPUTS))
@pytest.mark.parametrize("fault", ["missing", "altered", "symlink"])
def test_damaged_inputs_stop_before_reading_archives(tmp_path, name, fault, monkeypatch):
    root = tmp_path.resolve()
    pins = {}
    for filename in review.INPUTS:
        path = root / filename
        data = filename.encode()
        path.write_bytes(data)
        pins[filename] = ("institution", "", len(data), review.digest(data))
    monkeypatch.setattr(review, "INPUTS", pins)
    monkeypatch.setattr(review, "_servers", lambda _: pytest.fail("Opened archive before verifying both inputs"))
    target = root / name
    if fault == "missing":
        target.unlink()
    elif fault == "altered":
        target.write_bytes(b"!" + target.read_bytes()[1:])
    else:
        target.symlink_to(target.rename(root / "real"))
    with pytest.raises(ValueError):
        review.build(root, root / "output")
    assert not (root / "output").exists()


def test_offline_template_escapes_component_text_and_pins_inline_code():
    page = review.render({"components": [{"name": "</script><script>alert(1)</script>"}]}).decode()
    assert "default-src 'none'" in page and "@@" not in page and "<script>alert" not in page
    assert r"\u003c/script\u003e" in page
    for tag in ("script", "style"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        assert f"{tag}-src 'sha256-{b64encode(sha256(block.encode()).digest()).decode()}'" in page


@pytest.mark.parametrize("fault", ["missing", "altered", "extra", "archive"])
def test_output_check_rejects_damage_and_never_overwrites(tmp_path, monkeypatch, fault):
    root = tmp_path.resolve()
    out = root / "review"
    report = dict(components=[], sha256sums="0" * 64, counts={}, release=review.VERSION, **review.FLAGS)
    name = review.inventory._text(b"text")
    monkeypatch.setattr(review, "collect", lambda _: (report, {}, {name: b"text"}))
    pins = review.build(root, out)
    assert review.build(root, out, check=True) == pins
    if fault == "missing":
        (out / name).unlink()
    else:
        (out / {"altered": name, "extra": "extra.txt", "archive": review.ARCHIVE}[fault]).write_bytes(b"changed")
    with pytest.raises(ValueError):
        review.build(root, out, check=True)
    with pytest.raises(FileExistsError):
        review.build(root, out)


def test_actual_release_matches_reviewed_inputs_and_notice_files(tmp_path):
    folder = review.ROOT.parent / "output"
    if not all((folder / name).exists() for name in review.INPUTS):
        pytest.skip("The two private release archives are only available on the packaging host")
    out = tmp_path.resolve() / "review"
    data = review.build(folder, out)
    assert review.build(folder, out, check=True) == data
    report = json.loads((out / "report.json").read_bytes())
    assert all(report[flag] is False for flag in review.FLAGS)
    counts = report["counts"]
    assert counts["groups"] == {"npm": 69, "npm-nested": 149, "python": 22, "browser": 13, "server": 1}
    assert (counts["rows"], counts["originals"], counts["issues"], counts["missing_text"],
            counts["missing_version"]) == (254, 189, 38, 6, 8)
    for edition, expected in (("standard", 241), ("google", 249)):
        for host in ("macos-arm64", "ubuntu-amd64"):
            assert counts["targets"][edition + "/" + host] == expected
    locks = json.loads((out / "locks.json").read_bytes())
    assert review.digest(review.encode(locks)) == report["locks_sha256"]
    assert [len(locks["editions"][e]["python"]) for e in ("standard", "google")] == [12, 20]
    assert len(locks["npm"]) == 98
    excluded = [r for r in locks["npm"] if not r["reference_targets"]]
    assert len(excluded) == 29 and all(r["optional"] for r in excluded)
    assert all(len(e["browser"]["assets"]) == 5 and e["browser"]["notice_count"] == 14
               for e in locks["editions"].values())
    semver = [r for r in report["components"] if r["name"] == "semver"]
    assert len(semver) == 2 and {r["version"] for r in semver} == {"7.8.6"}
    sbom = json.loads((out / "software.cdx.json").read_bytes())
    assert sbom["compositions"] == [{"aggregate": "incomplete"}] and len(sbom["components"]) == 254
    issues = list(csv.reader(StringIO((out / "issues.csv").read_text(encoding="utf-8-sig"))))
    assert len(issues) == 39 and all(len(row) == 9 for row in issues)
    assert not any(cell.lstrip().startswith(("=", "+", "-", "@")) for row in issues for cell in row)
    with ZipFile(out / review.ARCHIVE) as archive:
        notices = {name for r in report["components"] for name in r["notices"]}
        assert len(notices) == 189
        assert set(archive.namelist()) == notices | {"report.json", "software.cdx.json", "locks.json", "START.html",
                                                    "SHA256SUMS", "issues.csv", "README.md"}
        for name in archive.namelist():
            raw = archive.read(name)
            assert raw == (out / name).read_bytes()
            assert all(pattern not in raw for pattern in (b"/Users/", b"/private/var/", b"BEGIN OPENSSH PRIVATE KEY"))
            if name in notices:
                assert review.inventory._text(raw) == name
