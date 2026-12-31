"""Negative controls for the .53 acceptance gate. No installation is executed."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import shutil
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts.portal_update import access_release as release, menu_release as prior


if sys.platform == "win32":
    pytest.skip("Release media verification requires POSIX file checks", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "docs/testing/assets/access53"
gate = SimpleNamespace(**run_path(str(ROOT / "tests/isolated/check_access_release.py")))


@pytest.fixture
def receipts(tmp_path, monkeypatch):
    # Exercise real report shapes without depending on hundreds of MB of
    # release binaries. The independent media checks are exercised below.
    target = tmp_path.resolve() / "receipts"
    pages = {}
    for directory in ("mac-new", "ubuntu-new", "mac-update", "ubuntu-update"):
        shutil.copytree(SOURCE / directory, target / directory)
    for ed in ("standard", "google"):
        row = json.loads((SOURCE / "mac-new" / f"{ed}.json").read_bytes())
        pages[f"Autograde-Server-R10.49.53-{ed}-macos-arm64.zip"] = row["page_sha256"]
    row = json.loads((SOURCE / "mac-update/standard.json").read_bytes())
    tools = {"classroom": row["classroom_sha256"], "maintain": row["maintenance_sha256"]}
    monkeypatch.setitem(gate.check.__globals__, "_media", lambda *_: (pages, tools))
    return target


def test_matrix_is_complete_scoped_and_portable(receipts):
    path = receipts / "mac-new/standard.json"
    row = json.loads(path.read_bytes())
    row["elapsed_seconds"] = 1.25
    row["navigation"]["installed_menu"]["chrome"] = "201.0.0.5"
    path.write_text(json.dumps(row))
    output = receipts / "acceptance.json"
    args = ["--evidence", str(receipts), "--server", "server", "--update", "update", "--output", str(output)]
    gate.main(args)
    report = json.loads(output.read_bytes())
    assert report["ok"] and report["synthetic"] and report["release"] == "R10.49.53"
    assert report["upgrades"] == report["fresh_installs"] == report["verified_restores"] == report["program_rollbacks"] == 4
    assert report["mac_browser_trials"] == 4 and report["mac_fault_recovery_trials"] == 2
    assert report["ubuntu_vm_browser_tested"] is report["ubuntu_vm_fault_injection"] is False
    assert report["production_approved"] is report["redistribution_approved"] is report["external_google_account_tested"] is False
    assert report["hash_only_targets"] == ["ubuntu-amd64"]
    assert len(report["artifacts_sha256"]) == 7 and len(report["evidence_sha256"]) == 12
    assert report["evidence_sha256"]["mac-new/standard.json"] == sha256(path.read_bytes()).hexdigest()
    assert str(receipts) not in output.read_text()
    with pytest.raises(SystemExit):
        gate.main(args)  # Keep the original acceptance record.


@pytest.mark.parametrize("scope,key,value", [
    ("mac-new", "release", prior.VERSION),
    ("mac-new", "ok", 1),
    ("mac-new", "production_approved", True),
    ("mac-new", "redistribution_approved", True),
    ("mac-new", "external_google_account_tested", True),
    ("mac-new", "synthetic", False),
    ("mac-new", "google_local_check", False),
    ("mac-new", "server_sha256", release.ARCHIVES["standard"]),
    ("mac-new", "kit_sha256", "0" * 64),
    ("mac-new", "wheel_sha256", "a2" * 32),
    ("mac-new", "page_sha256", "b7" * 32),
    ("mac-new", "elapsed_seconds", float("nan")),
    ("mac-new", "portal_and_api_history", [60, 100, 100]),
    ("mac-new", "bad_digest_rejected", False),
    ("mac-new", "previous_ide_session_revoked", False),
    ("mac-new", "restore_history_verified", False),
    ("mac-new", "second_restore_rejected", False),
    ("mac-new", "restored_course_count", True),
    ("mac-new", "navigation.installed_menu.layouts", 35),
    ("mac-new", "navigation.installed_menu.menu_keyboard", False),
    ("mac-new", "navigation.installed_menu.student_tabs", False),
    ("mac-new", "navigation.installed_menu.teacher_layout_sha256", "aa11" * 16),
    ("mac-new", "navigation.installed_menu.access.geometry_sha256", "cd34" * 16),
    ("mac-new", "navigation.installed_menu.access.simulated_denial", 401),
    ("mac-new", "navigation.installed_menu.access.max_main_movement_px", 1),
    ("mac-new", "navigation.installed_menu.access.max_heading_movement_px", False),
    ("mac-update", "navigation.installed_menu.access.restricted_links_hidden", False),
    ("mac-update", "navigation.installed_menu.access.delayed_live_success", False),
    ("mac-update", "navigation.installed_menu.access.transitions", 23),
    ("mac-update", "navigation.installed_menu.access.widths", [1366]),
    ("mac-update", "interruption_recovery", False),
    ("mac-update", "missing_css_recovery", False),
    ("mac-update", "offline_sha256", "1" * 64),
    ("mac-update", "cache_release", "R10.49.51"),
    ("mac-update", "update_sha256", "a" * 64),
    ("mac-update", "before", release.ARCHIVES["google"]),
    ("mac-update", "transition", release.REVERSE),
    ("mac-update", "schema.data_changed", True),
    ("mac-update", "scoped_instructor_403", []),
    ("mac-update", "rollback.transition", prior.REVERSE),
    ("mac-update", "rollback.program_only", False),
    ("mac-update", "rollback.latest_score", 100),
    ("mac-update", "rollback.configured_files_and_databases_equal", False),
    ("mac-update", "rollback.stale_backup_blocked", False),
    ("mac-update", "rollback.latest_and_best_exports_verified", False),
    ("mac-update", "rollback.submission_sources_verified", 2),
    ("mac-update", "preservation.submission_receipts", 1),
    ("mac-update", "post_submission_backup_receipts", 2),
    ("ubuntu-new", "navigation.readiness_restricted", False),
    ("ubuntu-new", "platform", "darwin"),
    ("ubuntu-update", "navigation.existing_proxy_preserved", False),
    ("ubuntu-update", "wrong_sha_rejected", False),
    ("ubuntu-update", "student_private_source_restored", False),
    ("ubuntu-update", "preservation.identity_history_compared", False),
])
def test_wrong_or_unsafe_observations_rejected(receipts, scope, key, value):
    path = receipts / scope / "google.json"
    obj = row = json.loads(path.read_bytes())
    *prefix, last = key.split(".")
    for part in prefix:
        obj = obj[part]
    row[last] = value
    path.write_text(json.dumps(obj))
    with pytest.raises(ValueError, match=scope + "|cache_release|inconsistent Mac"):
        gate.check(receipts, None, None)


@pytest.mark.parametrize("defect", ["absent", "empty", "duplicate", "symlink", "missing_field", "no_access", "route"])
def test_partial_evidence_never_creates_acceptance(receipts, defect):
    path = receipts / "mac-update/standard.json"
    row = json.loads(path.read_bytes())
    if defect == "absent":
        path.unlink()
    elif defect == "empty":
        path.write_bytes(b"")
    elif defect == "symlink":
        path.rename(path.with_suffix(".real"))
        path.symlink_to(path.with_suffix(".real"))
    elif defect == "duplicate":
        path.write_text('{"production_approved":true,' + json.dumps(row)[1:])
    else:
        if defect == "missing_field":
            del row["production_approved"]
        elif defect == "no_access":
            del row["navigation"]["installed_menu"]["access"]
        else:
            row["routes"][-1]["https"]["instructor_login"] = False
        path.write_text(json.dumps(row))
    output = receipts / "acceptance.json"
    with pytest.raises(SystemExit):
        gate.main(["--evidence", str(receipts), "--server", "s", "--update", "u", "--output", str(output)])
    assert not output.exists()


@pytest.mark.parametrize("scope,file,replace", [
    ("ubuntu-update", "staged.sha256", release.DELIVERIES[release.UPDATE]),
    ("ubuntu-update", "staged.sha256", prior.ARCHIVES["google"]),
    ("ubuntu-new", "staged.sha256", release.SETUP_PIN),
    ("ubuntu-new", "vm.txt", "[VM] trial result 0"),
    ("ubuntu-update", "vm.txt", release.DELIVERIES[release.UPDATE]),
    ("ubuntu-new", "vm.txt", "  standard.json"),
])
def test_vm_transcript_or_staged_digest_mismatch(receipts, scope, file, replace):
    path = receipts / scope / file
    text = path.read_text()
    assert replace in text
    path.write_text(text.replace(replace, "0" * 64))
    with pytest.raises(ValueError, match="Ubuntu"):
        gate.check(receipts, None, None)


@pytest.fixture
def media(tmp_path, monkeypatch):
    server, update = tmp_path.resolve() / "server", tmp_path.resolve() / "update"
    server.mkdir()
    update.mkdir()
    (server / "START.html").write_bytes(b"start")
    pins = {}
    for name in release.DELIVERIES:
        path = (update if name == release.UPDATE else server) / name
        with ZipFile(path, "x") as archive:
            if name == release.UPDATE:
                archive.writestr("maintain.py", b"maintenance")
                archive.writestr("classroom.py", b"classroom")
            else:
                archive.writestr("START.html", name.encode())
        pins[name] = sha256(path.read_bytes()).hexdigest()
    listing = "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in server.iterdir()).encode()
    (server / "SHA256SUMS").write_bytes(listing)
    monkeypatch.setattr(release, "DELIVERY_PIN", sha256(listing).hexdigest())
    monkeypatch.setattr(release, "DELIVERIES", pins)
    return server, update


@pytest.mark.parametrize("name", sorted(release.DELIVERIES))
def test_each_actual_artifact_is_verified_independently(media, name):
    server, update = media
    pages, tools = gate._media(server, update)
    assert len(pages) == 6 and tools["maintain"] == sha256(b"maintenance").hexdigest()
    path = (update if name == release.UPDATE else server) / name
    with path.open("ab") as stream:
        stream.write(b"!")  # Valid ZIP, same names, incorrect file digest.
    with pytest.raises(ValueError):
        gate._media(server, update)


@pytest.mark.parametrize("defect", ["missing", "extra", "listing", "guide", "alias"])
def test_media_scope_is_fixed(media, defect):
    server, update = media
    if defect == "missing":
        (update / release.UPDATE).unlink()
    elif defect == "extra":
        (server / "old.ZIP").write_bytes(b"old")
    elif defect == "alias":
        path = update / release.UPDATE
        path.rename(update / "moved")
        path.symlink_to(update / "moved")
    else:
        (server / ("SHA256SUMS" if defect == "listing" else "START.html")).write_bytes(b"changed")
    with pytest.raises(ValueError):
        gate._media(server, update)
