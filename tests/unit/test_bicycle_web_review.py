"""Offline evidence checks. The final test also reads the local release when available."""
from base64 import b64encode
from collections import Counter
from hashlib import sha256, sha512
from io import BytesIO
from pathlib import Path
import sys
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import bicycle_web_review as review
finally:
    sys.path.pop(0)


def _sha(data):
    return sha256(data).hexdigest()


def test_archives_require_both_the_lock_integrity_and_the_original_review_pin():
    output = BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name in ("index.js", "index.js.map", "lib/types.d.ts", "a.d.mts", "b.d.cts"):
            entry = tarfile.TarInfo("package/" + name)
            entry.size = 1
            archive.addfile(entry, BytesIO(b"x"))
    raw = output.getvalue()
    lock = {"integrity": "sha512-" + b64encode(sha512(raw).digest()).decode()}
    ref = dict(lock, evidence=_sha(raw))
    assert review._tar_members(raw, lock, ref) == {"index.js": _sha(b"x")}
    with pytest.raises(ValueError, match="npm"):
        review._tar_members(raw, lock, dict(ref, evidence=_sha(b"bad")))
    with pytest.raises(ValueError, match="npm"):
        review._tar_members(raw, {"integrity": "other"}, ref)


def test_runtime_tree_rejects_drift_missing_or_extra_files_and_aliases(tmp_path):
    path = tmp_path / "unchanged-package.json"
    path.write_bytes(b"{}")
    js = tmp_path / "index.js"
    js.write_bytes(b"x")
    expected = {path.name: _sha(b"{}"), js.name: _sha(b"x")}
    review._verify_tree(tmp_path, expected)
    with pytest.raises(ValueError):
        review._verify_tree(tmp_path, {path.name: expected[path.name]})
    js.write_bytes(b"y")
    with pytest.raises(ValueError):
        review._verify_tree(tmp_path, expected)
    js.unlink()
    with pytest.raises(ValueError):
        review._verify_tree(tmp_path, expected)
    js.hardlink_to(path)
    with pytest.raises(ValueError):
        review._verify_tree(tmp_path, dict.fromkeys(expected, _sha(b"{}")))


def test_semver_replacement_cannot_self_assert_the_deployed_hash():
    receipt = {"original": {"files_sha256": review.semver.ORIGINAL},
               "replacement": {"component": "semver@7.8.6", "files_sha256": review.semver.UPDATED},
               "license": "ISC", "action": "verify", "ok": True}
    prefix = "dist/compiled/semver/"
    members = {prefix + name: digest for name, digest in review.semver.ORIGINAL.items()}
    updated = dict(members)
    review._replacement(updated, receipt)
    assert updated[prefix + "index.js"] == review.semver.UPDATED["index.js"]
    receipt["replacement"]["files_sha256"] = review.semver.ORIGINAL
    with pytest.raises(ValueError, match="semver"):
        review._replacement(members, receipt)


def test_original_supplement_and_shipped_notices_are_verified_separately(tmp_path):
    key = f"notices/{_sha(b'license')}.txt"
    (tmp_path / "notices").mkdir()
    (tmp_path / key).write_bytes(b"license")
    source = {"kind": "package", "file": key, "origin": "LICENSE"}
    item = {"notice_sources": [source], "notices": [key]}
    files = {}
    with pytest.raises(ValueError, match="내장 고지"):
        review._notices(item, tmp_path, "pkg", {}, files)
    review._notices(item, tmp_path, "pkg", {"pkg/LICENSE": _sha(b"license")}, files)
    assert files == {key: b"license"}
    source["kind"] = "supplement"
    assert "별도" in review._notices(item, tmp_path, "pkg", {}, files)
    (tmp_path / key).write_bytes(b"other")
    with pytest.raises(ValueError, match="고지 원문"):
        review._notices(item, tmp_path, "pkg", {}, files)
    source["file"] = item["notices"][0] = "../notice.txt"
    with pytest.raises(ValueError, match="고지 경로"):
        review._notices(item, tmp_path, "pkg", {}, files)


def test_failure_leaves_other_components_and_notices_untouched(tmp_path, monkeypatch):
    (tmp_path / "report.json").write_text('{"components":[]}', encoding="utf-8")
    files = {"previous": b"keep"}

    def web(resources, reference, components, additions):
        additions["new"] = b"unverified"
        return []

    monkeypatch.setattr(review, "_web", web)
    with pytest.raises(FileNotFoundError, match="Practice"):
        review.collect(tmp_path, tmp_path, files)
    assert files == {"previous": b"keep"}


def test_mac_15_runtime_matches_pinned_archives_and_browser_texts():
    output = ROOT.parent / "output"
    resources = output / "Autograde-Python-Bicycle-Mac-1.5/Autograde Python.app/Contents/Resources"
    reference = output / "Autograde-Python-Review-R10.49.32"
    if not all(path.exists() for path in (resources, reference, review.runtime.OFFLINE)):
        pytest.skip("Local Mac release and offline review archives are not installed")
    files = {}
    rows = review.collect(resources, reference, files)
    assert Counter(row["group"] for row in rows) == {"mac-web": 15, "mac-web-nested": 147, "mac-browser": 13}
    assert len(files) == 128
    assert all(row["targets"] == ["mac-app"] and len(row["evidence"]) == 64 for row in rows)
    assert {key for row in rows for key in row["notices"]} == files.keys()
    assert all(key == f"notices/{_sha(text)}.txt" for key, text in files.items())
    assert all(row["issues"] for row in rows if not row["notices"] or not row["version"])
    assert not any("undici" in row["origin"] for row in rows)
    semver, = [row for row in rows if row["name"] == "semver"]
    assert semver["version"] == "7.8.6" and semver["evidence"] == review.semver.UPDATED["index.js"]
    browser = [row for row in rows if row["group"] == "mac-browser"]
    assert sum(not row["version"] for row in browser) == 6
    assert sum(any("일반 실습 ZIP" in issue for issue in row["issues"]) for row in browser) == 5
