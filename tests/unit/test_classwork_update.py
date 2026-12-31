"""Check the exact portal update and both editions against retained offline media."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The offline institution updater uses POSIX locks.", allow_module_level=True)

from autograde.deployment_backup import create_snapshot
from autograde.student_deadlines import extend
from scripts import build_classwork_update as kit, build_portal_candidate, build_progress_update
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.portal_update import classwork_release as release, deadlines_release as prior
import test_fast_update_recovery as recovery
import test_progress_update as switches
from test_restore_lab_reports import (  # noqa: F401
    COURSE, RELEASE, _publish, classroom, draft, lab, publish, room,
)


CANDIDATES = {
    1: "5389cd63cc491a5b2773a1c916b90c2c19ba3113b25bc10a94cc1870939b9c9e",
    2: "18e91402b22861c2127b9fb6192ffd8db8bd142c2c17e7ae8cc5e4029d542580",
}


@pytest.fixture(scope="module")
def packet():
    body = kit.package()
    assert sha256(body).hexdigest() == kit.PIN
    return body


@pytest.fixture
def distribution(monkeypatch, packet):
    monkeypatch.setattr(build_progress_update, "package", lambda pair: {release: packet}[pair])
    return switches.Distribution(release)


def test_single_step_tool_is_pinned_and_excludes_schema_28(packet):
    assert release.COMMITS[1] == prior.COMMITS[2]
    assert release.COMMITS[2][:12] == "7e38d1d20d87"
    for pin, (edition, step) in prior.RELEASES.items():
        assert release.RELEASES.get(pin) == ((edition, 1) if step == 2 else None)
    with ZipFile(BytesIO(packet)) as archive:
        assert archive.read("progress_release.py") == Path(release.__file__).read_bytes()
        assert len(set(archive.namelist())) == len(archive.namelist())
        assert all(name.endswith(".py") for name in archive.namelist())


@pytest.fixture(scope="module")
def media_root():
    base = os.environ.get("AUTOGRADE_ASSISTED_MEDIA") or os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    output = Path(base or Path(__file__).resolve().parents[3] / "output").resolve()
    if not base and any(not (output / f"Autograde-Portal-Review-{revision[:12]}/candidate").exists()
                        for revision in release.COMMITS.values()):
        pytest.skip("Set AUTOGRADE_ASSISTED_MEDIA to the two retained candidate folders' parent.")
    return output


@pytest.fixture(scope="module")
def media(media_root):
    roots = {}
    with TemporaryDirectory() as scratch:
        for step, revision in release.COMMITS.items():
            folder = media_root / ("Autograde-Portal-Review-" + revision[:12]) / "candidate"
            build_portal_candidate.verify(folder, CANDIDATES[step])
            metadata = json.loads((folder / "portal/release.json").read_bytes())
            assert metadata["source_commit"] == revision and metadata["trial"] and not metadata["production_approved"]
            for edition in ("standard", "google"):
                row = metadata["editions"][edition]
                raw = (folder / "portal" / row["file"]).read_bytes()
                assert sha256(raw).hexdigest() == row["zip_sha256"] == release.INSTALLERS[edition, step]
                assert row["server_sha256"] == (prior if step == 1 else release).ARCHIVES[edition]
                files = verified_server(BytesIO(raw), edition, row["server_sha256"])
                dest = Path(scratch).resolve() / f"{edition}-{step}"
                roots[edition, step] = prepare(files, dest).parent / "source"
        yield roots


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_only_same_edition_and_direction_permitted(media, distribution, edition, other, tmp_path, monkeypatch):
    tool = tmp_path.resolve() / "tool"
    distribution.install_tool(tool)
    launcher, _, policy = recovery._load(tool, monkeypatch)
    for step in (1, 2):
        source = media[edition, step]
        manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
        assert launcher["identify"](manifest) == release.RELEASES[policy.core._fingerprint(manifest)] == (edition, step)
        assert policy.core._fingerprint(policy.core._inspect(source)) == release.PAYLOADS[edition, step]
        assert (source / "src/autograde/backup_report_health.py").is_file() == (step == 2)
    for command in ("upgrade-plan", "upgrade", "rollback-plan", "rollback"):
        undo = command.startswith("rollback")
        start, end = (2, 1) if undo else (1, 2)
        source, target = media[edition, start], media[edition, end]
        proof = policy.check_compatibility(source, target, command)
        assert proof["reviewed_transition"] == (release.REVERSE if undo else release.TRANSITION)
        assert proof["platform_schema"] == proof["source_platform_schema"] == 29
        assert proof["edition"] == edition and proof["migration_required"] is False
        assert proof["storage_sha256"] == release.PAYLOADS[edition, start]
        assert proof["target_sha256"] == release.PAYLOADS[edition, end]
        with pytest.raises(ValueError):
            policy.check_compatibility(source, media[other, end], command)
        with pytest.raises(ValueError):
            policy.check_compatibility(target, source, command)


def _check_backup(root, package, verifier, snapshot, release_id, expected=None):
    # Use the installed release's own backup reader, isolated from the checkout.
    command = [sys.executable, "-IB", "-c",
               "import sys,runpy; sys.path.insert(0,sys.argv.pop(1)); import autograde; "
               "assert autograde.__file__.startswith(sys.path[0]+'/'); "
               "runpy.run_path(sys.argv.pop(1),run_name='__main__')", package, verifier,
               "--root", root, "--backup", snapshot["archive"], "--backup-sha256", snapshot["sha256"],
               "--release-id", release_id]
    result = subprocess.run(command, capture_output=True, cwd=root, timeout=45)
    assert result.returncode == int(expected is not None), (result.stdout, result.stderr)
    for marker in (b"private marker", b"990001", str(root).encode()):
        assert marker not in result.stdout + result.stderr
    status = json.loads(result.stdout)
    assert status["verified"] is (expected is None)
    if expected:
        assert status["code"] == expected
    else:
        proof = status["preservation"]
        assert proof["assignment_history_compared"] is proof["report_history_compared"] is True
        assert proof["report_templates"] == proof["report_revisions"] == 1
    assert not list(root.glob(".verify-upgrade-*"))


@pytest.mark.parametrize("edition,step", [("standard", 1), ("google", 2)])
def test_latest_backup_must_include_extension_and_draft(media, packet, lab, tmp_path, edition, step):
    root = tmp_path.resolve()
    wheel, = (media[edition, step] / "release").glob("*.whl")
    package = root / "installed"
    with ZipFile(wheel) as archive:
        for item in archive.namelist():
            if item.startswith("autograde/"):
                archive.extract(item, package)
    verifier = root / "upgrade_backup.py"
    with ZipFile(BytesIO(packet)) as archive:
        verifier.write_bytes(archive.read("engine/upgrade_backup.py"))
    config = root / "pilot.csv"
    config.write_text("key,value\ndata_root," + str(lab.admin.paths.root) + "\n")

    def backup():
        return create_snapshot(lab.admin.paths, root / "vault", config=config, release_id="original")

    draft(lab, "private marker")
    old = backup()
    _check_backup(root, package, verifier, old, "original")
    extend(lab.admin.state, course_key=COURSE, assignment_id=RELEASE, student_key="990001",
           due_at=datetime(2099, 2, 1, tzinfo=timezone.utc), actor="teacher", reason="private marker")
    _check_backup(root, package, verifier, old, "original", "assignment_history_mismatch")
    fresh = backup()
    _check_backup(root, package, verifier, fresh, "other", "backup_installation_mismatch")
    _check_backup(root, package, verifier, fresh, "original")
    draft(lab, "private marker revised")
    _check_backup(root, package, verifier, fresh, "original", "report_history_mismatch")


@pytest.mark.skipif(sys.version_info[:2] != (3, 12) or sqlite3.sqlite_version_info < (3, 37) or not os.geteuid(),
                    reason="The shipped launcher requires Python 3.12, SQLite 3.37+ and a non-root owner.")
@pytest.mark.parametrize("action,edition,current,target,installer,code", [
    ("upgrade", "standard", 1, 2, "standard", "UPD-BACKUP"),
    ("rollback", "google", 2, 2, "google", "UPD-BACKUP"),
    ("rollback", "standard", 1, 2, "standard", "UPD-MEDIA"),
    ("upgrade-plan", "standard", 1, 2, "google", "UPD-MEDIA"),
    ("upgrade-plan", "google", 1, 1, "google", "UPD-MEDIA"),
    ("unsupported", "google", 1, 2, "google", "UPD-ARGUMENT"),
])
def test_launcher_rejects_unusable_input_before_staging(
        media, media_root, packet, tmp_path, action, edition, current, target, installer, code):
    base = tmp_path.resolve()
    tool = base / kit.NAME
    tool.write_bytes(packet)
    root = base / "private school"
    (root / "source").mkdir(parents=True)
    (root / "deployment.json").write_text(json.dumps({"install_dir": str(root)}))
    name = ".autograde-source-manifest.json"
    (root / "source" / name).write_bytes((media[edition, current] / name).read_bytes())
    folder = media_root / f"Autograde-Portal-Review-{release.COMMITS[target][:12]}/candidate/portal"
    path = folder / f"Autograde-Portal-{installer}.zip"
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    process = subprocess.run([sys.executable, "-ISB", tool, "--root", root, "--installer", path, action],
                             cwd=base, timeout=45, capture_output=True)
    assert process.returncode != 0 and not process.stdout
    error = json.loads(process.stderr)
    assert error["ok"] is False and error["code"] == code
    assert b"private school" not in process.stderr and b"Traceback" not in process.stderr
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_packed_guides_match_approved_media_and_do_not_overwrite(tmp_path, packet):
    folder = tmp_path.resolve() / kit.FOLDER
    kit.build(folder)
    digest, name = kit.pack(folder)
    assert kit.pack(folder, check=True) == (digest, name)
    archive = folder.parent / name
    assert sha256(archive.read_bytes()).hexdigest() == digest
    with ZipFile(archive) as bundle:
        names = sorted((kit.NAME, "Mac.html", "START.html"))
        assert bundle.namelist() == sorted(f"{kit.FOLDER}/{item}" for item in [*names, "SHA256SUMS"])
        files = {item: bundle.read(f"{kit.FOLDER}/{item}") for item in [*names, "SHA256SUMS"]}
        assert files[kit.NAME] == packet
        assert files["SHA256SUMS"] == "".join(
            f"{sha256(files[item]).hexdigest()}  {item}\n" for item in names).encode()
        for title in ("Mac.html", "START.html"):
            for value in ("3d1ca87cd4ba", "7e38d1d20d87", kit.NAME, kit.PIN, "rollback-plan", "recover-upgrade",
                          release.INSTALLERS["standard", 2], release.INSTALLERS["google", 2]):
                assert value.encode() in files[title]
    for method in (kit.build, kit.pack):
        with pytest.raises((ValueError, OSError)):
            method(folder)
    (folder / "START.html").write_bytes(b"older guide")
    with pytest.raises(ValueError):
        kit.pack(folder, check=True)
    assert sha256(archive.read_bytes()).hexdigest() == digest
