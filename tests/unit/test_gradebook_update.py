"""Check the sealed gradebook switcher on local media and a disposable two-course school."""
from contextlib import closing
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
    pytest.skip("Institutional server maintenance uses POSIX locks", allow_module_level=True)

from scripts import build_gradebook_update as kit, build_portal_candidate, build_progress_update
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.portal_update import gradebook_release as release
import test_fast_update_recovery as recovery
from test_progress_update import Distribution, _pin_fixtures, populated as populated, verify_class


@pytest.fixture(scope="module")
def packet():
    return kit.package()


@pytest.fixture
def distribution(monkeypatch, packet):
    # Route the existing transaction harness to the sealed package under test.
    monkeypatch.setattr(build_progress_update, "package", lambda pair: {release: packet}[pair])
    return Distribution(release)


@pytest.fixture
def school(tmp_path, monkeypatch, populated, distribution):
    trial = _pin_fixtures(recovery._campus(tmp_path, monkeypatch, distribution))
    trial.db = trial.root / "data/state.sqlite3"
    trial.db.write_bytes(populated)
    trial.original = recovery._private(trial.root)
    return trial


def _draft(trial, revision=-1, columns='[{"_restore":{"version":1}}]'):
    with closing(sqlite3.connect(trial.db)) as db, db:
        db.execute("""INSERT INTO course_gradebooks
            (draft_id,course_key,title,filename,sheet_name,status,base_revision,columns_json,selected_json,created_at)
            VALUES('test_second','come2201','test','test.xlsx','sheet','draft',?,?,'[]','2026-01-01')""",
                   (revision, columns))


def _diagnose(packet, operation, exc):
    namespace = {}
    with ZipFile(BytesIO(packet)) as z:
        exec(z.read("assisted_diagnostics.py"), namespace)
    return namespace["failure"](operation, str(exc))


def test_reviewed_tool_is_reproducible_and_guided(tmp_path, packet):
    out = tmp_path.resolve() / kit.FOLDER
    kit.build(out)
    kit.build(out, check=True)
    assert (out / kit.NAME).read_bytes() == packet
    assert kit.digest(packet) == kit.PIN
    assert kit.digest(kit.previous.package()) == kit.previous.PIN
    for name in ("START.html", "Mac.html"):
        page = (out / name).read_text()
        for word in (kit.NAME, kit.PIN, kit.ACTION, *kit.ADVICE, release.INSTALLERS["standard", 2],
                     release.INSTALLERS["google", 2]):
            assert word in page
    result = subprocess.run([sys.executable, "-ISB", out / kit.NAME, "--invalid"], capture_output=True, timeout=30)
    assert result.returncode != 0
    error = json.loads(result.stderr)
    assert error["release"] == kit.LABEL and error["code"] == "UPD-ARGUMENT"
    (out / kit.NAME).write_bytes(packet[:-1])
    with pytest.raises(ValueError):
        kit.build(out, check=True)


@pytest.mark.parametrize("revision,columns", [(-1, '[{"key":"quiz"}]'), (4, '[{"_restore":{"version":1}}]'),
                                               (0, '[{"key":"a"},{"_restore":null}]')])
def test_pending_restoration_blocks_both_commands_without_changing_marks(school, packet, revision, columns):
    assert school.run("upgrade-plan")["status"] == "upgrade-available"
    assert school.run("upgrade")["status"] == "upgraded"
    verify_class(school)
    _draft(school, revision, columns)
    school.original = recovery._private(school.root)
    record = school.root / school.ops.RECORD
    installed = record.read_bytes()
    for action in ("rollback-plan", "rollback"):
        with pytest.raises(RuntimeError, match=kit.DRAFT) as error:
            school.run(action)
        response = _diagnose(packet, action, error.value)
        assert response["code"] == "UPD-GRADEBOOK-DRAFT" and kit.ACTION in response["next_action"]
        assert "come2201" not in str(response)
        assert record.read_bytes() == installed and not (school.root / school.ops.JOURNAL).exists()
        verify_class(school)
    # Explicit instructor resolution is simulated only in this disposable DB.
    with closing(sqlite3.connect(school.db)) as db, db:
        db.execute("DELETE FROM course_gradebooks WHERE draft_id='test_second'")
    school.original = recovery._private(school.root)
    assert school.run("rollback")["status"] == "rolled-back"
    verify_class(school)


def test_published_restoration_and_normal_draft_survive_both_switches(school):
    assert school.run("upgrade")["backup_checks"] == 2
    _draft(school, 1)
    with closing(sqlite3.connect(school.db)) as db, db:
        db.execute("""UPDATE course_gradebooks SET status='published',version=2,course_key='come3105',
                      draft_id='restored' WHERE draft_id='test_second'""")
    _draft(school, 0, '[{"key":"quiz"}]')
    school.original = recovery._private(school.root)
    assert school.run("rollback-plan")["status"] == "rollback-available"
    assert school.run("rollback")["backup_checks"] == 2
    verify_class(school)
    assert school.run("upgrade")["status"] == "upgraded"
    verify_class(school)


@pytest.mark.parametrize("problem", ["partial", "wal", "not-json", "[]", '[{"a":0,"a":0}]', '[{},42]'])
def test_unreadable_drafts_are_not_assumed_safe(school, packet, problem):
    if problem == "wal":
        school.db.with_name("state.sqlite3-wal").write_bytes(b"uncommitted")
    elif problem == "partial":
        with closing(sqlite3.connect(school.db)) as db, db:
            db.execute("DROP TABLE course_gradebook_rows")
    else:
        _draft(school, 0, problem)
    before = school.db.read_bytes()
    with pytest.raises(ValueError, match=kit.CHECK) as error:
        school.ops._check_gradebook_drafts(school.root)
    assert _diagnose(packet, "rollback-plan", error.value)["code"] == "UPD-GRADEBOOK-CHECK"
    assert school.db.read_bytes() == before


def test_rechecks_even_after_backup_verification_before_publishing_rollback(school, monkeypatch, packet):
    assert school.run("upgrade")["status"] == "upgraded"
    checks = []
    original = school.ops._verify_backup

    def interrupt(*args):
        result = original(*args)
        checks.append(result)
        if len(checks) == 2:
            _draft(school)
            school.original = recovery._private(school.root)
        return result

    monkeypatch.setattr(school.ops, "_verify_backup", interrupt)
    with pytest.raises(RuntimeError, match=kit.DRAFT) as error:
        school.run("rollback")
    assert len(checks) == 2
    report = _diagnose(packet, "rollback", error.value)
    assert report["code"] == "UPD-GRADEBOOK-DRAFT" and report["state"] == "previous_restored"
    assert school.run("upgrade-plan")["status"] == "up-to-date"
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    verify_class(school)


@pytest.fixture(scope="module")
def media():
    base = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    output = Path(base or kit.ROOT.parent / "output").resolve()
    pins = {1: "523a7b0bf24ef63969effabb28772fc2a3ce2db4e0eb5cf1de5649638f994fa1",
            2: "08de10c0aa15965f1fcb8092a6f759c74c8388e0c5c91cfe898ac84d922bfffb"}
    roots = {}
    with TemporaryDirectory() as tmp:
        for version, commit in release.COMMITS.items():
            folder = output / ("Autograde-Portal-Review-" + commit[:12]) / "candidate"
            if not base and not folder.exists():
                pytest.skip("Supply both reviewed institution kits to verify real archives")
            build_portal_candidate.verify(folder, pins[version])
            report = json.loads((folder / "portal/release.json").read_bytes())
            assert report["source_commit"] == commit
            for edition in ("standard", "google"):
                row = report["editions"][edition]
                media = (folder / "portal" / row["file"]).read_bytes()
                key = edition, version
                assert kit.digest(media) == release.INSTALLERS[key] == row["zip_sha256"]
                if version == 2:
                    assert row["server_sha256"] == release.ARCHIVES[edition]
                files = verified_server(BytesIO(media), edition, row["server_sha256"])
                roots[key] = prepare(files, Path(tmp).resolve() / f"{edition}-{version}").parent / "source"
        yield roots


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_exact_archives_same_edition_only(tmp_path, monkeypatch, distribution, media, edition, other):
    folder = tmp_path.resolve() / "tool"
    distribution.install_tool(folder)
    policy = recovery._load(folder, monkeypatch)[2]
    manifests = []
    for index in (1, 2):
        root = media[edition, index]
        manifest = json.loads((root / ".autograde-source-manifest.json").read_bytes())
        manifests.append(manifest)
        key = edition, index
        assert policy._review(root, installed=False) == (key, policy.core._fingerprint(manifest), release.PAYLOADS[key])
    old, new = manifests
    assert old.keys() == new.keys() and {k for k in old if old[k] != new[k]} == {
        "src/autograde/course_gradebook.py", "src/autograde/gradebook_excel.py",
        "src/autograde/instructor_gradebook.py", "release/school_autograde-0.1.0-py3-none-any.whl"}
    for action in ("upgrade-plan", "upgrade", "rollback-plan", "rollback"):
        undo = action.startswith("rollback")
        a, b = (2, 1) if undo else (1, 2)
        current, target = media[edition, a], media[edition, b]
        report = policy.check_compatibility(current, target, action)
        assert report["reviewed_transition"] == (release.REVERSE if undo else release.TRANSITION)
        assert report["edition"] == edition and report["rollback_supported"] is (not undo)
        assert report["target_sha256"] == release.PAYLOADS[edition, b]
        assert report["migration_required"] is False
        with pytest.raises(ValueError):
            policy.check_compatibility(current, media[other, b], action)
