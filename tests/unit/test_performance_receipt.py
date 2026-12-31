"""Saved CLI responses agree only on the same server release, backup and observations."""
import json
import os
import subprocess
import sys

import pytest

from scripts import performance_receipt as report


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Python installer runs on Ubuntu or Mac")
SECRET = "school-private"
SNAPSHOT = "20261226T070900Z-3354ff00eecc"


def replies(edition="standard"):
    _, old, new = report.EDITIONS[edition]
    result = dict(snapshot_id=SNAPSHOT, services_started=False, offline_checks_passed=True,
                  restored=False, access_review_required=False, access_review_confirmed=False,
                  checks=dict(closure_history_source="installation", reference_closures=0,
                              identity_history_compared=True, submission_history_compared=True,
                              closure_history_compared=True, seat_history_compared=True,
                              external_digest_checked=True, legacy_roster_omitted=False,
                              assignments=5, submission_receipts=1460, material_objects=0))
    changed = dict(snapshot_id=SNAPSHOT, current_release=f"{SECRET}-{old}", target_release=f"{SECRET}-{new}",
                   edition=edition, status="upgraded", inspected_version="R10.49.38",
                   installed_version="R10.49.39", requested_version="R10.49.39",
                   reviewed_transition="performance-r10.49.38-r10.49.39", started=False,
                   migration_required=False, rollback_supported=False, data_restored=False,
                   portal_assets_verified=True, next_steps=["</body><img src='file:///home/private'>"],
                   schema_verification=dict(verified=True, from_schema=28, to_schema=28, data_changed=False))
    return json.loads(json.dumps([dict(ok=True, result=r) for r in (result, changed, result)]))


def encode(data):
    return [json.dumps(r).encode() for r in data]


def folder(tmp_path):
    root = tmp_path.resolve() / "receipts"
    root.mkdir(mode=0o700)
    for i, (key, blob) in enumerate(zip(report.SOURCES, encode(replies()))):
        f = root / key
        f.write_bytes(blob)
        os.utime(f, (100 + i, 100 + i))
    return root


@pytest.mark.parametrize('edition', list(report.EDITIONS))
def test_private_identifiers_and_any_extra_data_cannot_reach_page(edition):
    data = replies(edition)
    data[0]["private"] = "000007 student"
    html = report.report(encode(data)).decode()
    assert report.EDITIONS[edition][0] in html and "1,460" in html and "0<span>" in html
    for term in (SECRET, SNAPSHOT, "file://", "000007", "%%", "<script", "<img"):
        assert term not in html


@pytest.mark.parametrize("i,path,value", [
    (0,"ok",1), (1,"ok",False), (2,"result.snapshot_id","20261227T070900Z-3354ff00eecc"),
    (0,"result.snapshot_id",None), (0,"result.services_started",True),
    (0,"result.restored",True), (2,"result.offline_checks_passed",1),
    (2,"result.access_review_required",True), (0,"result.access_review_confirmed",True),
    (0,"result.checks.submission_history_compared",0), (2,"result.checks.closure_history_source","record"),
    (0,"result.checks.closure_history_compared",False), (2,"result.checks.seat_history_compared",False),
    (0,"result.checks.external_digest_checked","true"), (2,"result.checks.identity_history_compared",None),
    (1,"result.current_release", f"wrong-{report.EDITIONS['standard'][1]}"),
    (1,"result.target_release",f"{SECRET}-{report.EDITIONS['google'][2]}"),
    (1,"result.edition","google"), (1,"result.installed_version","R10.49.38"),
    (1,"result.reviewed_transition","none"), (1,"result.status","up-to-date"),
    (1,"result.data_restored",True), (1,"result.started",True), (1,"result.portal_assets_verified",False),
    (1,"result.schema_verification.data_changed",True), (1,"result.schema_verification.from_schema",27),
    (1,"result.requested_version","R10.49.40"), (1,"result.inspected_version","R10.49.39"),
    (1,"result.migration_required",True), (1,"result.rollback_supported",True)
])
def test_mixed_or_incomplete_reports_refused(i, path, value):
    data = replies()
    obj = data[i]
    *keys, last = path.split(".")
    for key in keys:
        obj = obj[key]
    obj[last] = value
    with pytest.raises(report.Mismatch):
        report.report(encode(data))


@pytest.mark.parametrize("key", report.COUNTERS)
@pytest.mark.parametrize("value", [123, -1, False, 0.0, 2**63, "0"])
def test_verify_all_compare_counts(key, value):
    data = replies()
    data[2]["result"]["checks"][key] = value
    with pytest.raises(report.Mismatch):
        report.report(encode(data))


@pytest.mark.parametrize("raw", [b'[]', b'{}{}', b'{"ok":true,"ok":false}', b'{"ok":NaN}', b'\xff', b"["*2000])
def test_corrupt_input_is_not_reflected(raw):
    with pytest.raises(report.Mismatch) as caught:
        report.parse(raw, "after.json")
    assert raw not in str(caught.value).encode()


def test_command_is_standalone_and_only_publishes_once(tmp_path):
    root = folder(tmp_path)
    argv = [sys.executable, "-ISB", report.__file__, "--receipts", root]
    subprocess.run(argv, cwd=root.parent, capture_output=True, check=True)
    path = root / "REPORT.html"
    assert path.stat().st_mode & 0o777 == 0o600
    original = path.read_bytes()
    again = subprocess.run(argv, cwd=root.parent, capture_output=True)
    assert again.returncode and path.read_bytes() == original
    assert str(root).encode() not in again.stderr


@pytest.mark.parametrize("bad", ["symlink", "hardlink", "extra", "order", "size", "public", "folder-alias"])
def test_file_guards_do_not_publish_on_mistake(tmp_path, bad):
    root = folder(tmp_path)
    target = root / "before.json"
    if bad in ("symlink", "hardlink"):
        outside = target.rename(root.parent / "other")
        (target.symlink_to if bad == "symlink" else target.hardlink_to)(outside)
    elif bad == "extra":
        (root / "note").touch()
    elif bad == "order":
        os.utime(target, (104,104))
    elif bad == "size":
        target.write_bytes(b"X" * (report.LIMIT + 1))
    elif bad == "public":
        root.chmod(0o755)
    else:
        alias = root.parent / "alias"
        alias.symlink_to(root)
        root = alias
    with pytest.raises(report.Mismatch):
        report.create(root)
    assert not (root / "REPORT.html").exists()
