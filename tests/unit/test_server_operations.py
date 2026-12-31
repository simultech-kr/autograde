"""Operator commands only proceed against matched and stopped installations."""
import io
import json
from hashlib import sha256
import os
import re
import secrets
import signal
import subprocess
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import build_server_operations as build
from scripts.portal_setup import operations as ops, operate_cli as cli


SID = "20261226T231510Z-012345abcdef"
SECRET = "private-do-not-print"
RELEASE = "classroom-" + ops.MANIFESTS["standard"][:16]


def _private(path):
    path.mkdir(mode=0o700)
    return path


def _archive(path, root, **extra):
    entry = tarfile.TarInfo("manifest.json")
    payload = json.dumps(dict(schema="autograde-backup-v1", source_root=str(root / "data"),
                               snapshot_id=SID, release_id=RELEASE) | extra).encode()
    entry.size = len(payload)
    with tarfile.open(path, "w:gz") as package:
        package.addfile(entry, io.BytesIO(payload))
    path.chmod(0o600)
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def fixture(tmp_path):
    base = tmp_path.resolve()
    root = _private(base / "server")
    _private(root / "data")
    _private(root / "run")
    ref = _private(base / "reference")
    (ref / "state.sqlite3").write_bytes(b"comparison fixture")
    archive = _private(base / "vault") / ("autograde-backup-" + SID + ".tar.gz")
    options = SimpleNamespace(action="restore", archive=archive, sha256=_archive(archive, root),
                              compare_data_root=ref, confirm=SID)
    return root, options


def _reply(command, *items):
    checks = {k: True for k in (*ops.HISTORY, "external_digest_checked")}
    if command == "status":
        return {"ok": True, "result": {"running": False}}
    if command == "rehearse":
        return {"ok": True, "result": dict(services_started=False, offline_checks_passed=True, restored=False,
                                            access_review_required=False, checks=checks, snapshot_id=SID)}
    assert command == "restore"
    return {"ok": True, "result": dict(checks=checks, snapshot_id=SID, release_id=RELEASE, started=False,
                                        restored=True, restored_course_count=2, access_review_required=False)}


@pytest.mark.parametrize("apply", [True, False])
def test_positive_comparison_and_apply_return_only_selected_values(fixture, apply):
    root, request = fixture
    if not apply:
        request.action = "rehearse"
    calls = []

    def execute(command, *items):
        calls.append(command)
        report = _reply(command, *items)
        report["result"]["private"] = SECRET
        if "checks" in report["result"]:
            report["result"]["checks"]["private"] = SECRET
        return report

    receipt = ops.recover(root, RELEASE, request, execute)
    assert receipt["restored"] is apply and not receipt["started"]
    assert calls == ["status", "rehearse"] + (["status", "restore"] if apply else [])
    assert SECRET not in str(receipt) and str(root) not in str(receipt)
    assert set(receipt["checks"]) == {*ops.HISTORY, "external_digest_checked"}


@pytest.mark.parametrize("issue,code", [
    ("bad_hash", "digest"), ("wrong_id", "confirmation"), ("archive_link", "archive"),
    ("multi_link", "archive"), ("public_file", "archive"), ("changed_release", "version"),
    ("different_root", "version"), ("invalid_id", "archive"), ("missing_state", "history"),
    ("public_reference", "history"), ("active_target", "fresh"), ("old_lock", "fresh"),
    ("modified_archive", "digest"), ("reference_alias", "history"), ("cross_backup", "archive"),
])
def test_no_restore_when_file_inputs_disagree(tmp_path, fixture, issue, code):
    root, req = fixture
    ref, vault, old = req.compare_data_root, req.archive.parent, req.archive
    if issue == "bad_hash":
        req.sha256 = "0" * 64
    elif issue == "wrong_id":
        req.confirm = SID[:-1] + "0"
    elif issue == "archive_link":
        req.archive = vault / "shortcut"
        req.archive.symlink_to(old)
    elif issue == "multi_link":
        (vault / "duplicate").hardlink_to(old)
    elif issue == "public_file":
        old.chmod(0o644)
    elif issue == "changed_release":
        req.sha256 = _archive(old, root, release_id=SECRET)
    elif issue == "different_root":
        req.sha256 = _archive(old, root, source_root=SECRET)
    elif issue == "invalid_id":
        req.sha256 = _archive(old, root, snapshot_id=SECRET)
    elif issue == "missing_state":
        (ref / "state.sqlite3").unlink()
    elif issue == "public_reference":
        ref.chmod(0o755)
    elif issue == "active_target":
        (root / "data/owner").write_text(SECRET)
    elif issue == "old_lock":
        (root / "run/supervisor.lock").touch()
    elif issue == "modified_archive":
        old.write_bytes(b"damaged")
    elif issue == "reference_alias":
        req.compare_data_root = tmp_path.resolve() / "alias"
        req.compare_data_root.symlink_to(ref, target_is_directory=True)
    elif issue == "cross_backup":
        req.archive = old.rename(ref / "file.tar.gz")

    def execute(command, *items):
        assert command == "status"
        return _reply(command)

    with pytest.raises(ops.Problem) as err:
        ops.recover(root, RELEASE, req, execute)
    assert err.value.code == code and SECRET not in str(err.value)
    if issue == "active_target":
        assert (root / "data/owner").read_text() == SECRET


@pytest.mark.parametrize("bad", [*ops.HISTORY, "external_digest_checked", "services_started", "access_review_required",
                                 "snapshot_id", "offline_checks_passed", "server_changed"])
def test_no_apply_on_missing_assurance_or_restart(fixture, bad):
    root, request = fixture
    calls = []

    def execute(command, *items):
        calls.append(command)
        assert command != "restore"
        reply = _reply(command)
        if command == "rehearse":
            info = reply["result"]
            if bad in info["checks"]:
                info["checks"][bad] = 1
            elif bad in info:
                info[bad] = "invalid"
        elif bad == "server_changed" and len(calls) > 1:
            reply["result"]["running"] = True
        return reply

    with pytest.raises(ops.Problem) as err:
        ops.recover(root, RELEASE, request, execute)
    assert err.value.code == ("busy" if bad == "server_changed" else "history")


@pytest.mark.parametrize("issue", ["running", "bad_reply", "wrong_file", "wrong_digest", "public", "internal", "alias", "ok"])
def test_backup_result_is_pinned_and_checked(fixture, issue):
    root, req = fixture
    dest = req.archive.parent
    if issue == "public":
        dest.chmod(0o755)
    elif issue == "internal":
        dest = root / "data"
    elif issue == "alias":
        dest = root.parent / "linked"
        dest.symlink_to(req.archive.parent, target_is_directory=True)

    def execute(action, *args):
        if action == "status":
            return {"ok": True, "result": {"running": issue == "running"}}
        assert issue not in {"running", "public", "internal", "alias"}
        assert args == ("--destination", dest)
        if issue == "bad_reply":
            return {"result": {"error": SECRET}}
        return {"result": dict(snapshot_id=SID, sha256=req.sha256 if issue != "wrong_digest" else "8"*64,
                               backup="completed", archive=SECRET if issue == "wrong_file" else str(req.archive))}

    if issue == "ok":
        result = ops.backup(root, dest, execute)
        assert result["filename"] == req.archive.name and result["sha256"] == req.sha256
        assert str(dest) not in str(result)
    else:
        with pytest.raises(ops.Problem) as err:
            ops.backup(root, dest, execute)
        assert SECRET not in str(err.value)


def test_command_parser_rejects_unexpected_values_without_echo(capsys):
    for bad in (["status", "--archive", SECRET], ["status", "--profile", SECRET, "--profile", "other"],
                ["backup", "--dest", SECRET], ["restore", "--archive", SECRET], [SECRET]):
        with pytest.raises(SystemExit) as exc:
            cli.arguments(bad)
        assert exc.value.code == 2
        output = capsys.readouterr()
        assert SECRET not in output.err + output.out


def test_cli_does_not_return_private_command_errors(tmp_path):
    folder = tmp_path.resolve()
    tool = folder / build.TOOL
    tool.write_bytes(build.tool())
    with ZipFile(tool) as z:
        assert z.testzip() is None and len(ops.driver.pins(z.read("archives.sha256"))) >= 6
    if os.geteuid() == 0 or sys.version_info[:2] != (3, 12):
        return
    result = subprocess.run([sys.executable, "-ISB", tool, "status", "--profile", SECRET, "--json"],
                            cwd=folder, capture_output=True, text=True, timeout=15)
    assert result.returncode == 1 and SECRET not in result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["schema"] == "autograde.operations.v1" and report["code"] == "configuration"
    assert not any(report[k] for k in ("ok", "production_approved", "signed"))


def test_original_operator_input_stays_unchanged_during_inspection(fixture, monkeypatch):
    root, req = fixture
    base = root.parent
    source = base / "classroom.json"
    profile = dict(schema="autograde.deployment.v1", deployment="institution", platform="ubuntu",
                   installation_id="room", install_dir=str(root), web_url="https://room.test",
                   api_url="https://api.room.test", tls_certificate=str(base / "cert"),
                   tls_key=str(base / "key"), allowed_cidrs=["192.168.0.0/24"],
                   http_server="uvicorn-asgi", instructor_assignment_languages="python",
                   runner_image="lab.test/grader@sha256:" + "a" * 64)
    source.write_text(json.dumps(profile, indent=2))
    monkeypatch.setattr(ops.host, "machine", lambda: "ubuntu-arm64")
    monkeypatch.setattr(ops, "installation", lambda *args: RELEASE)

    def inspect(action, copy, kits, pins):
        assert action == "inspect" and copy != source and copy.read_bytes() == source.read_bytes()
        # The normalized form contains ssh_port, prohibited in institutional input.
        assert ops.host.profile_from(copy, "ubuntu-arm64")["ssh_port"] == 22
        return dict(ok=True, web_build_verified=True)

    monkeypatch.setattr(ops.driver, "exercise", inspect)
    installed, result, release = ops._inspect(source, req.archive.parent, {}, _private(base / "work"))
    assert installed == root and release == RELEASE and result["ssh_port"] == 22
    source.write_text(json.dumps(result))
    with pytest.raises(ops.Problem, match="classroom.json"):
        ops._inspect(source, req.archive.parent, {}, _private(base / "retry"))


@pytest.mark.parametrize("interrupt", [signal.SIGINT, signal.SIGTERM])
@pytest.mark.parametrize("bad", [True, False])
def test_terminal_interrupt_cannot_split_final_data_and_config_commit(fixture, monkeypatch, interrupt, bad):
    root, _ = fixture

    def original_handler(*args):
        raise KeyboardInterrupt()

    saved = signal.signal(interrupt, original_handler)

    def invoke(argv, directory, env, timeout):
        assert timeout is None
        signal.raise_signal(interrupt)
        if bad:
            raise OSError("restore interrupted")
        return subprocess.CompletedProcess(argv, 0, stdout=b'{"ok":true,"result":{"restored":true}}')

    try:
        monkeypatch.setattr(ops.driver, "invoke", invoke)
        if bad:
            with pytest.raises(OSError):
                ops._execute(root, {}, "restore")
        else:
            assert ops._execute(root, {}, "restore")["result"]["restored"] is True
        assert signal.getsignal(interrupt) is original_handler
    finally:
        signal.signal(interrupt, saved)


@pytest.mark.parametrize("builder,source,page", [
    (build.build_server_setup, "README.md", "START.html"),
    (build, "OPERATE.md", "OPERATE.html"),
])
def test_generated_links_work_only_inside_the_distributed_guide(tmp_path, builder, source, page):
    original = (build.ROOT / "scripts/portal_setup" / source).read_text(encoding="utf-8")
    assert not any(f"]({path})" in original for path in (page, "SHA256SUMS"))
    folder = tmp_path.resolve() / "kit"
    builder.build(folder)
    with ZipFile(folder / builder.ZIP) as package:
        links = re.findall(r"\]\(([^)]+)\)", package.read("README.md").decode("utf-8"))
        assert set(links) == {page, "SHA256SUMS"}
        assert all(package.read(link) for link in links)


def test_published_operations_kit_is_exact_and_reproducible(tmp_path):
    target = tmp_path.resolve() / "ops"
    built = build.build(target)
    assert not built["production_approved"] and not built["signed"]
    assert built["sha256"] == build.build(target, check=True)["sha256"]
    with ZipFile(target / build.ZIP) as package:
        assert sorted(package.namelist()) == sorted(["README.md", "OPERATE.html", "SHA256SUMS", build.TOOL])
        for field in package.namelist():
            assert package.read(field) == (target / field).read_bytes()
    with pytest.raises(FileExistsError):
        build.build(target)
    (target / "OPERATE.html").write_bytes(b"edited")
    with pytest.raises(ValueError):
        build.build(target, check=True)


@pytest.mark.parametrize("revoke", ["faculty_grant", "password", "account"])
def test_operator_declines_a_real_valid_backup_after_access_revocation(tmp_path, revoke):
    """A matching archive digest cannot override a more recent access decision."""
    from autograde import deployment_backup
    from autograde.backup_integrity import SnapshotCheckError
    from autograde.course_admin import CourseAdminService
    from autograde.instructor_identity import InstructorIdentityStore
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    base = tmp_path.resolve()
    root = _private(base / "replacement")
    paths = AppPaths(_private(root / "data")).ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    CourseAdminService(PlatformStateStore(paths.database))
    faculty = InstructorIdentityStore(paths.root / "instructor-identities.sqlite3", browser_auth=True)
    faculty.initialize()
    faculty.create("owner", "시험 관리자", "admin", secrets.token_hex(18))
    faculty.create("teacher", "시험 담당자", "instructor", secrets.token_hex(18))
    faculty.set_grant("teacher", "come2201", allowed=True)
    original = deployment_backup.create_snapshot(paths, _private(base / "vault"), release_id=RELEASE)
    if revoke == "faculty_grant":
        faculty.set_grant("teacher", "come2201", allowed=False)
    elif revoke == "account":
        faculty.set_active("teacher", False)
    else:
        faculty.set_password("teacher", secrets.token_hex(18))
    reference = paths.root.rename(base / "offline-copy")
    target = _private(root / "data")
    req = SimpleNamespace(action="restore", archive=base / original["archive"],
                          compare_data_root=reference, confirm=original["snapshot_id"], sha256=original["sha256"])
    evidence = []

    def apply(command, *args):
        if command == "status":
            return _reply(command)
        assert command == "rehearse"
        archive, _, pin, _, latest = args
        try:
            deployment_backup.rehearse_restore(archive, sha256=pin, compare_data_root=latest)
        except SnapshotCheckError as exc:
            evidence.append(exc.code)
            raise ValueError from None
        pytest.fail("Latest authority change not detected")

    with pytest.raises(ops.Problem) as error:
        ops.recover(root, RELEASE, req, apply)
    assert error.value.code == "history"
    assert evidence == ["instructor_authority_mismatch"]
    assert not any(target.iterdir())
