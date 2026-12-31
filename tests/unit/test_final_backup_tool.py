"""Witness issuance, record storage, execution gates and delivery packaging."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
import shutil
import sqlite3
import subprocess
import sys
from zipfile import ZipFile

import pytest

from autograde import deployment_backup as db
from autograde.closure_history import issue_history
from autograde.course_admin import CourseAdminService
from autograde.instructor_identity import InstructorIdentityStore
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from scripts import build_continuity as build
from scripts.deploy.upgrade_backup import verify
from scripts.portal_setup import continuity as tool, continuity_cli as cli
from scripts.portal_setup import copy_check
from scripts.portal_update import ide_release

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX operator")
RELEASE = "campus-ffffffffffffffff"


@pytest.fixture
def stopped(tmp_path, monkeypatch, request):
    edition = getattr(request, "param", None)
    release = "campus-" + ide_release.MANIFESTS[edition][:16] if edition else RELEASE
    parent = tmp_path.resolve()
    parent.chmod(0o700)
    root = parent / "server"
    for name in (".", "run", "data", "source/scripts/deploy"):
        (root / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ("installation.json", "deployment.json", "run/supervisor.lock", "pilot.csv"):
        (root / name).touch(mode=0o600)
    (root / "pilot.csv").write_text("key,value\ndata_root,data\n")
    helper = root / "source/scripts/deploy/upgrade_backup.py"
    shutil.copyfile(build.ROOT / "scripts/deploy/upgrade_backup.py", helper)
    paths = AppPaths(root / "data").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    admin = CourseAdminService(PlatformStateStore(paths.database))
    admin.set_status("come2201", "archived")
    preview = admin.deletion_preview("come2201")
    admin.delete_course("come2201", confirm_course="come2201", expected_state=preview["expected_state"])
    store = InstructorIdentityStore(root / "data/instructor-identities.sqlite3", browser_auth=True)
    store.initialize()
    store.prepare_browser_auth()
    with closing(sqlite3.connect(root / "data/aux.db")) as conn, conn:
        conn.execute("CREATE TABLE other(value INTEGER)")
        conn.execute("INSERT INTO other VALUES (1)")
    backup = db.create_snapshot(paths, parent, config=root / "pilot.csv", release_id=release)
    sid, digest, archive = backup["snapshot_id"], backup["sha256"], Path(backup["archive"])
    folder, scratch = parent / "record", parent / "scratch"
    scratch.mkdir(mode=0o700)
    calls = []

    def invoke(cmd, cwd, env, **_):
        assert cwd == root
        if helper in cmd:
            assert cmd[-6:] == ["--backup", archive, "--backup-sha256", digest, "--release-id", release]
            result = verify(root, archive, digest, release)
        else:
            assert "export-closure-history" in cmd and cmd[-1] == scratch / "closures.json"
            data, receipt = issue_history(paths)
            cmd[-1].touch(mode=0o600)
            cmd[-1].write_bytes(data)
            result = dict(ok=True, result=receipt)
        return SimpleNamespace(returncode=0, stdout=json.dumps(result))

    def execute(command, *args):
        calls.append(command)
        if command == "status":
            return dict(ok=True, result=dict(running=False))
        assert command == "rehearse"
        source, *flags = args
        assert source == archive
        options = {key[2:].replace("-", "_"): value for key, value in zip(flags[::2], flags[1::2], strict=True)}
        return dict(ok=True, result=db.rehearse_restore(source, **options))

    monkeypatch.setattr(tool.driver, "invoke", invoke)
    return SimpleNamespace(root=root, path=folder, scratch=scratch, archive=archive, sid=sid, calls=calls, edition=edition,
        execute=execute, issue=lambda: tool.seal(root, release, archive, sid, digest, folder, scratch, {}, execute))


def _copy_config(base, google):
    return dict(schema="autograde.deployment.v1", deployment="institution", platform="ubuntu",
                installation_id="campus", install_dir=str(base / "server"), google_client_enabled=google,
                web_url="https://127.0.0.1:20010", api_url="https://127.0.0.1:20000",
                runner_image="lab.test/grader@sha256:" + "a" * 64, allowed_cidrs=["127.0.0.1/32"],
                tls_certificate=str(base / "leaf.pem"), tls_key=str(base / "leaf.key"),
                http_server="uvicorn-asgi", instructor_assignment_languages="python", course_keys=[])


def _transfer(stopped):
    root = stopped.root.parent
    copied = root / "private-transfer"
    copied.mkdir(mode=0o700)
    proof = stopped.issue()
    args = SimpleNamespace(profile=root / "classroom.json", archive=copied / stopped.archive.name,
                           record=copied / "record", snapshot_id=stopped.sid,
                           archive_sha256=sha256(stopped.archive.read_bytes()).hexdigest(),
                           record_sha256=proof["record_sha256"])
    args.profile.write_text(json.dumps(_copy_config(root, stopped.edition == "google")))
    shutil.copy2(stopped.archive, args.archive)
    shutil.copytree(stopped.path, args.record)
    return args


@pytest.mark.parametrize("stopped", ["standard", "google"], indirect=True)
def test_copy_check_shipped_zipapp_needs_no_installation_or_extraction(stopped):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Requires original .61 operations package")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"])
    ops = media / "Autograde-Intake-R10.49.61/Autograde-Server-Operations-R10.49.61.zip"
    out = stopped.scratch / "check"
    built = build.build_copy_check(ops, out)
    assert build.build_copy_check(ops, out, check=True) == dict(built, checked=True)
    assert not built["production_approved"] and not built["signed"]
    with ZipFile(out / "Autograde-CheckCopy-R10.49.61.zip") as outer:
        assert set(outer.namelist()) == {"Autograde-CheckCopy.pyz", "README.md", "SHA256SUMS"}
        assert outer.read("Autograde-CheckCopy.pyz") == (out / "Autograde-CheckCopy.pyz").read_bytes()
    args = _transfer(stopped)
    stopped.root.rename(stopped.scratch / "original")
    directory = args.archive.parent

    def run(expected, *extra):
        before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in directory.rglob("*")}
        command = [sys.executable, "-ISB", str(out / "Autograde-CheckCopy.pyz"), "--json"]
        for key, value in vars(args).items():
            command.extend(("--" + key.replace("_", "-"), str(value)))
        child = subprocess.run([*command, *extra], cwd=directory, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=20, text=True)
        for secret in (*map(str, vars(args).values()), "come2201", "private-transfer", "campus"):
            assert secret not in child.stdout + child.stderr
        assert before == {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in directory.rglob("*")}
        if expected == "usage":
            assert child.returncode == 2 and "Traceback" not in child.stderr
            return
        result = json.loads(child.stdout)
        assert not child.stderr and child.returncode == int(expected != "matched")
        assert result["code"] == expected and result["ok"] is (expected == "matched")
        assert result["action"] == "check_copy" and result["release"] == "R10.49.61"
        assert result["latest_data_compared"] is result["restore_tested"] is result["production_approved"] is False

    run("matched")
    run("usage", "--snapshot-id", "other")
    run("usage", "--confirm-access-review", args.snapshot_id)
    config = json.loads(args.profile.read_bytes())
    args.profile.write_text(json.dumps(dict(config, google_client_enabled=not config["google_client_enabled"])))
    run("mismatch")
    args.profile.write_text(json.dumps(dict(config, installation_id="another-campus")))
    run("mismatch")
    args.profile.write_text(json.dumps(config))
    args.archive.write_bytes(b"damaged")
    run("archive")


def test_copy_checker_rejects_inconsistent_or_changing_transfers(stopped, monkeypatch):
    monkeypatch.setitem(copy_check.ops.MANIFESTS, "standard", "f" * 64)
    args = _transfer(stopped)
    assert copy_check.check(args) == "matched"
    for field, value, expected in (
            ("archive_sha256", "f" * 64, "mismatch"), ("record_sha256", "f" * 64, "record"),
            ("record_sha256", "z" * 64, "ledger"), ("snapshot_id", "bad", "ledger"),
            ("snapshot_id", "20261226T161212Z-123456789abc", "mismatch"), ("profile", args.archive, "profile")):
        assert copy_check.check(SimpleNamespace(**(vars(args) | {field: value}))) == expected
    folder = args.archive.parent
    alias = folder / "alias"
    alias.symlink_to(args.archive)
    assert copy_check.check(SimpleNamespace(**(vars(args) | {"archive": alias}))) == "archive"
    alias.unlink()
    alias.hardlink_to(args.archive)
    assert copy_check.check(args) == "archive"
    alias.unlink()
    folder.chmod(0o755)
    assert copy_check.check(args) == "archive"
    folder.chmod(0o700)
    stamp = copy_check.ops._stamp

    def change(*params):
        stamp(*params)
        (args.record / "closures.json").write_bytes(b"unexpected change")

    monkeypatch.setattr(copy_check.ops, "_stamp", change)
    assert copy_check.check(args) == "changed"
    assert copy_check.check(args) == "record"


def test_checked_ledger_covers_real_deleted_course_and_rehearsal_uses_no_original(stopped):
    source = stopped
    receipt = source.issue()
    pin = receipt["record_sha256"]
    assert set(f.name for f in source.path.iterdir()) == {"proof.json", "closures.json"}
    for path in source.path.iterdir():
        assert not path.stat().st_mode & 0o077 and b"come2201" not in path.read_bytes()
    assert source.calls == ["status", "rehearse", "rehearse"]
    (source.root / "data").rename(source.root / "outside")
    (source.root / "data").mkdir(mode=0o700)
    (source.root / "run/supervisor.lock").unlink()
    record, reply = tool.recover(source.root, RELEASE, source.archive, source.path, pin, False, None, source.execute)
    assert record["history_counts"]["reference_closures"] == 1
    assert reply["latest_data_compared"] is False and reply["access_review_required"] is True
    assert not reply["restored"] and not any((source.root / "data").iterdir())


@pytest.mark.parametrize("mutation", ["file", "db", "pilot", "changed_verifier"])
def test_final_record_detects_later_changes_even_if_the_counts_still_match(stopped, mutation):
    root = stopped.root
    if mutation == "file":
        (root / "data/private-note").write_bytes(b"new")
    elif mutation == "db":
        with closing(sqlite3.connect(root / "data/aux.db")) as conn, conn:
            conn.execute("UPDATE other SET value=2")
    elif mutation == "pilot":
        (root / "pilot.csv").write_text("key,value\ndata_root,data\nlisten,127.0.0.1\n")
    else:
        (root / "source/scripts/deploy/upgrade_backup.py").write_bytes(b"# unexpected helper")
    with pytest.raises(ValueError):
        stopped.issue()
    assert not stopped.path.exists() and stopped.calls.count("rehearse") == 2


@pytest.mark.parametrize("name", ["installation.json", "deployment.json", "pilot.csv", "run/supervisor.lock"])
def test_competing_writer_blocks_seal(stopped, name):
    import fcntl
    with (stopped.root / name).open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            stopped.issue()
    assert stopped.calls == ["status"] and not stopped.path.exists()


@pytest.mark.parametrize("mutation", ["symlink", "hardlink", "mode", "extra", "swapped", "duplicate"])
def test_witness_cannot_be_silently_replaced_or_made_public(tmp_path, mutation):
    base = tmp_path.resolve()
    folder = base / "record"
    content = b"private"
    record = dict(closure_sha256=sha256(content).hexdigest())
    tool._publish(folder, record, content)
    path = folder / "proof.json"
    pin = sha256(path.read_bytes()).hexdigest()
    assert tool._load(folder, pin) == record
    if mutation in {"symlink", "hardlink"}:
        other = path.rename(base / "original")
        (path.symlink_to if mutation == "symlink" else path.hardlink_to)(other)
    elif mutation == "mode":
        path.chmod(0o644)
    elif mutation == "extra":
        (folder / "new").touch()
    elif mutation == "duplicate":
        path.write_bytes(b'{"closure_sha256":"a","closure_sha256":"b"}')
        pin = sha256(path.read_bytes()).hexdigest()
    else:
        (folder / "closures.json").write_bytes(content[::-1])
    with pytest.raises(ValueError):
        tool._load(folder, pin)


def test_rehearse_and_restore_have_separate_explicit_confirmations():
    paths = ["--profile", "a", "--kits", "b", "--archive", "c", "--record", "d", "--record-sha256", "e"]
    for args in (["restore", *paths], ["rehearse", *paths, "--confirm-access-review", "x"],
                 ["rehearse", *paths, "--record-sha256", "f"], ["seal", *paths]):
        with pytest.raises(SystemExit) as error:
            cli.arguments(args)
        assert error.value.code == 2


def test_operator_error_never_leaks_exception_data(monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(sys, "argv", ["example"])
        def fail(*_):
            raise ValueError("private-student")
        patch.setattr(cli, "ZipFile", fail)
        response = cli.report(SimpleNamespace(action="restore"))
        assert response["ok"] is False and "private" not in str(response)


def test_operator_rejects_altered_delivery_before_reading_code(tmp_path):
    bad = tmp_path.resolve() / "operator.zip"
    with ZipFile(bad, "w") as archive:
        archive.writestr("Autograde-Operate.pyz", b"not trusted")
    with pytest.raises(ValueError):
        build.tool(bad)
