"""Offline release evidence. The optional integration checks use existing local releases."""
from pathlib import Path
import json
import os
import re
import shutil
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / "build/python-professor-check/teach89"
sys.path.insert(0, str(ROOT))
try:
    from scripts import bicycle_notice_sources as evidence
finally:
    sys.path.pop(0)


def test_source_receipts_are_reviewable_without_a_network_or_release():
    inputs = evidence._inputs()
    font = json.loads(inputs["next-font-package.json"])
    assert (font["name"], font["version"], font["license"]) == ("@next/font", "16.4.6", "MIT")
    assert font["repository"] == {"directory": "packages/font", "url": "vercel/next.js"}
    assert font["devDependencies"]["fontkit"] == "2.0.2"
    receipts = json.loads(inputs["npm-receipts.json"])
    assert set(receipts) == {"client-only", "server-only", "unistore", "fontkit", "dfa"}
    for name, receipt in receipts.items():
        expected = f"https://registry.npmjs.org/{name}/-/{name}-{receipt['version']}.tgz"
        assert receipt["url"] == expected
        assert receipt["declared"] == "MIT"
        assert re.fullmatch("[0-9a-f]{64}", receipt["sha256"])
    for marker in ("client-only", "server-only"):
        assert receipts[marker]["members"] == 3
        assert receipts[marker]["readme_sha256"] is None


@pytest.mark.parametrize("change", ["link", "hardlink", "url", "metadata", "extra"])
def test_caller_cannot_redirect_or_replace_sources(tmp_path, monkeypatch, change):
    folder = tmp_path / "sources"
    shutil.copytree(evidence.INPUTS, folder)
    path = folder / "npm-receipts.json"
    if change in ("link", "hardlink"):
        original = tmp_path / "outside"
        path.rename(original)
        if change == "link":
            path.symlink_to(original)
        else:
            path.hardlink_to(original)
    elif change == "url":
        path.write_bytes(path.read_bytes().replace(b"registry.npmjs.org", b"example.org"))
    elif change == "metadata":
        path = folder / "next-font-package.json"
        path.write_bytes(path.read_bytes().replace(b"16.4.6", b"16.4.7"))
    else:
        (folder / "unaudited.txt").write_bytes(b"?")
    monkeypatch.setattr(evidence, "INPUTS", folder)
    with pytest.raises(ValueError):
        evidence._inputs()


def test_tampered_npm_archive_rejected_before_tar_parser(tmp_path, monkeypatch):
    (tmp_path / "client-only-0.0.1.tgz").write_bytes(b"invalid")
    monkeypatch.setattr(evidence.tarfile, "open", lambda **kw: pytest.fail("untrusted tar read"))
    with pytest.raises(ValueError, match="지문"):
        evidence.verify_archives(tmp_path)


def test_source_comparison_rejects_changes_and_unexpected_embedded_modules():
    sources = {"p.js": "good", "p.d.ts": "unused", "p.js.map": "unused"}
    good = {"prefix/p.js": "good", "prefix-other/q.js": "unrelated"}
    assert evidence._compare_subtree(good, "prefix/", sources) == 1
    for invalid in ({}, {"prefix/p.js": "changed"}, {**good, "prefix/q.js": "added"}):
        with pytest.raises(ValueError):
            evidence._compare_subtree(invalid, "prefix/", sources)


def test_edited_review_cannot_select_its_own_release(tmp_path):
    (tmp_path / "review.json").write_text('{"production_approved":true}', encoding="utf-8")
    with pytest.raises(ValueError, match="지문"):
        evidence.publish(tmp_path, tmp_path, tmp_path, tmp_path / "sidecar")


def test_npm_archive_replay_when_present():
    archives = STAGE / "notices/npm"
    if not archives.exists():
        pytest.skip("Original npm tarballs are not installed")
    assert evidence.verify_archives(archives) == 5


@pytest.mark.parametrize("version,release", list(evidence.REPORT_PINS))
def test_review_package_preserves_all_ten_open_rows(tmp_path, version, release):
    output = ROOT.parent / "output"
    ref = output / "Autograde-Python-Review-R10.49.32"
    mac_name = "Autograde-Python-Bicycle-Mac-" + version.removesuffix(".0")
    review_name = f"Autograde-Python-Delivery-Review-{version.removesuffix('.0')}-{release}"
    base = STAGE / "ready" if (STAGE / "ready" / mac_name).exists() else output
    if root := os.environ.get("AUTOGRADE_TEST_MAC_RELEASES"):
        if (Path(root) / mac_name).is_dir():
            base = Path(root)
    review, mac = base / review_name, base / mac_name
    if root := os.environ.get("AUTOGRADE_TEST_MAC_REVIEWS"):
        if (Path(root) / review_name).is_dir():
            review = Path(root) / review_name
    if not all(path.is_dir() for path in (mac, review, ref)):
        pytest.skip("Local reference, review or Mac release is absent")
    path = tmp_path / "supplement"
    summary = evidence.publish(review, ref, mac, path)
    assert summary == json.loads((path / "sources.json").read_bytes())
    assert summary["review_required_rows"] == 10 and summary["resolved_rows"] == 0
    assert summary["production_approved"] is False and summary["license_review_complete"] is False
    assert {entry["name"]: len(entry["rows"]) for entry in summary["cases"]} == {
        "client-only": 4, "server-only": 2, "unistore": 2, "@next/font": 2}
    assert sum(entry["matched_mac_files"] for entry in summary["cases"]) == 41
    assert all(entry["review_required"] for entry in summary["cases"])
    assert evidence.digest((path / "next-root-license.md").read_bytes()) == evidence.NEXT_LICENSE
    files = evidence.check.files_under(path)
    with ZipFile(path.with_suffix(".zip")) as archive:
        assert sorted(files) == archive.namelist()
        for key in files:
            assert archive.read(key) == (path / key).read_bytes()
    readme = (path / "README.md").read_text(encoding="utf-8")
    assert all(target in files or target.startswith(("https://registry.npmjs.org/", evidence.NEXT))
               for target in re.findall(r"\]\(([^)]+)\)", readme))
    assert all(evidence.check.fingerprint(path / key) == sha for key, sha in summary["evidence"].items())
    report = json.loads((review / "review.json").read_bytes())
    report["mac_version"] = "1.9.0" if version == "1.10.0" else "1.10.0"
    with pytest.raises(ValueError):
        evidence._scope(report)
    report["mac_version"] = version
    report["artifacts"]["standard"] = "0" * 64
    with pytest.raises(ValueError):
        evidence._scope(report)
