"""Test the second transfer kit without starting or modifying an installed server."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

pytest.importorskip("pwd", reason="Ubuntu transfer check")
from autograde.content_store import ContentService
from autograde.course_admin import CourseAdminService
from autograde.course_gradebook import CourseGradebook
from autograde.exam_papers import ExamPaperService
from autograde.platform_state import PlatformStateStore
from autograde.student_materials import StudentMaterialService
from scripts import build_transfer_review as builder
from scripts.portal_installer import transfer_review as tool
from test_bundle_platform_state import BundleFixture


GROUPS = {"grades", "materials", "exams", "results", "content"}
COURSE = "come2201"
NOW = datetime(2030, 6, 1, tzinfo=timezone.utc)
PRIVATE = "synthetic-private"
MARKER = dict(snapshot_id="20240101T000000Z-aabbccddeeff", last_success_at="2024-01-01T00:00:00Z")


def pack(archive, entries):
    with tarfile.open(archive, "w:gz") as tar:
        for name, data in entries:
            item = tarfile.TarInfo(name)
            if data is None:
                item.type, item.linkname = tarfile.SYMTYPE, PRIVATE
                tar.addfile(item)
            else:
                item.size = len(data)
                tar.addfile(item, BytesIO(data))
    archive.chmod(0o600)


@pytest.fixture
def site(tmp_path, monkeypatch):
    vault = tmp_path.resolve() / PRIVATE
    vault.mkdir(mode=0o700)
    root, archive = vault / "server", vault / "backup.tar.gz"
    data = root / "data"
    data.mkdir(mode=0o700, parents=True)
    state = PlatformStateStore(data / "state.sqlite3")
    CourseAdminService(state)
    marker = data / ".operations/backup-status.json"
    marker.parent.mkdir()
    marker.write_text(json.dumps(dict(MARKER, status="verified")))
    for name in ("installation.json", "deployment.json", "pilot.csv"):
        (root / name).write_bytes(b"synthetic")
    pack(archive, [("data/teacher-private", b"ignore"), ("data/state.sqlite3", state.database.read_bytes())])
    pin = sha256(archive.read_bytes()).hexdigest()
    owner = SimpleNamespace(host="1"*64)
    monkeypatch.setattr(tool.boot, "owner", lambda: (None, "synthetic.service"))
    monkeypatch.setattr(tool.check, "machine", lambda _: owner.host)
    monkeypatch.setattr(tool.check, "stopped", Mock())
    settings = dict(edition="standard", release="6e6e9655ee88", rubrics=False)
    monkeypatch.setattr(tool.check, "site", lambda *_: (settings, "synthetic-release"))

    def operation(install, action, *args):
        assert install == root and args[:3] == (archive, "--sha256", pin)
        if action == "verify-backup":
            return dict(release_id="synthetic-release", source_root=str(data), snapshot_id=MARKER["snapshot_id"],
                        created_at=MARKER["last_success_at"], checks={})
        assert action == "rehearse-restore"
        counts = {k: dict(backup=0, reference=0, missing=0, extra=0, changed=0) for k in tool.check.NAMES}
        return dict(snapshot_id=MARKER["snapshot_id"], services_started=False, restored=False,
                    offline_checks_passed=True, access_review_required=False, submission_comparison=counts,
                    checks=dict(closure_history_compared=True, submission_history_compared=True,
                                identity_history_compared=True))

    monkeypatch.setattr(tool.base, "command", operation)

    def step(phase="source", previous=None):
        return SimpleNamespace(phase=phase, root=root, archive=archive, sha256=pin, report=vault / (phase + ".json"),
                               previous=vault / (previous["phase"] + ".json") if previous else None,
                               previous_sha256=previous["report_sha256"] if previous else None,
                               reference=vault / "copy" if phase == "target" else None)

    return SimpleNamespace(state=state, vault=vault, data=data, archive=archive, marker=marker, step=step, owner=owner)


def test_source_target_restored_agree_without_repeating_archive_extraction(site, monkeypatch):
    extract = Mock(wraps=tool.baseline)
    monkeypatch.setattr(tool, "baseline", extract)
    result = None
    for phase, next_step in (("source", "target"), ("target", "restore"), ("restored", "private_lesson")):
        args = site.step(phase, result)
        if phase == "target":
            site.owner.host = "2"*64
            site.data.rename(args.reference)
            site.data.mkdir(mode=0o700)
        elif phase == "restored":
            shutil.copytree(site.vault / "copy", site.data, dirs_exist_ok=True)
            site.marker.write_text(json.dumps(dict(MARKER, status="restored")))
        result = tool.run(args)
        assert result["ok"] and result["version"] == 2 and result["next"] == next_step
        assert result["publication_checks"] == dict.fromkeys(GROUPS, True)
        raw = args.report.read_bytes()
        record = json.loads(raw)
        assert set(record) == {"version", "transfer", "publications"} and record["version"] == 2
        assert record["transfer"]["phase"] == phase
        assert record["publications"] == tool.audit(args.reference or site.data)
        assert result["report_sha256"] == sha256(raw).hexdigest()
        assert stat.S_IMODE(args.report.stat().st_mode) == 0o600
        assert not result["running"] and not result["production_approved"]
        serialized = json.dumps(result)
        for secret in (PRIVATE, COURSE, args.sha256, site.owner.host, *record["publications"].values()):
            assert secret not in serialized
        assert PRIVATE.encode() not in raw and COURSE.encode() not in raw
    extract.assert_called_once()
    assert not list(site.vault.glob(".transfer-check-*"))


def change(state, group):
    if group == "grades":
        CourseGradebook(state)
    elif group == "results":
        BundleFixture(state).assignment(result_policy="manual")
    else:
        service = {"materials": StudentMaterialService, "exams": ExamPaperService, "content": ContentService}[group]
        service(state, state.database.parent / group, clock=lambda: NOW).create(
            COURSE, actor="teacher", title=PRIVATE, opens_at=NOW, closes_at=NOW+timedelta(hours=1))


@pytest.mark.parametrize("group", sorted(GROUPS))
def test_stale_backup_has_specific_redacted_error(site, monkeypatch, capsys, group):
    change(site.state, group)
    args = site.step()
    command = ["transfer", "source", "--root", str(args.root), "--archive", str(site.archive),
               "--sha256", args.sha256, "--report", str(args.report)]
    monkeypatch.setattr(sys, "argv", command)
    mask = os.umask(0o077)
    try:
        assert tool.main() == 1
    finally:
        os.umask(mask)
    output = capsys.readouterr()
    assert not output.err
    assert json.loads(output.out) == {"ok": False, "error": group, "message": tool.ERRORS[group]}
    assert all(secret not in output.out for secret in (PRIVATE, COURSE, args.sha256, "state.sqlite3", str(site.vault)))
    assert not args.report.exists() and not list(site.vault.glob(".transfer-check-*"))


def test_audit_uses_only_the_named_regular_database_and_cleans_it(site, monkeypatch):
    pack(site.archive, [("../forbidden", b"private"), ("config/state.sqlite3", b"private"),
                        ("data/extra/state.sqlite3", b"private"), ("data/state.sqlite3", site.state.database.read_bytes()),
                        ("data/materials", b"private")])
    inspect = tool.audit
    roots = []

    def capture(root):
        roots.append(root)
        assert root.parent == site.vault and stat.S_IMODE(root.stat().st_mode) == 0o700
        assert [p.name for p in root.iterdir()] == ["state.sqlite3"]
        assert (root / "state.sqlite3").read_bytes() == site.state.database.read_bytes()
        return inspect(root)

    monkeypatch.setattr(tool, "audit", capture)
    assert tool.baseline(site.archive, tool.base.stamp(site.archive.stat())) == inspect(site.data)
    assert len(roots) == 1 and not roots[0].exists() and not (site.vault / "forbidden").exists()


@pytest.mark.parametrize("failure", ["missing", "empty", "link", "damaged", "broken", "replaced", "hardlink"])
def test_bad_archive_never_leaves_a_scratch_database(site, failure):
    entries = [("data/state.sqlite3", {"link": None, "empty": b""}.get(failure, b"invalid"))]
    pack(site.archive, [] if failure == "missing" else entries)
    if failure == "broken":
        site.archive.write_bytes(b"not tar")
    if failure == "hardlink":
        os.link(site.archive, site.vault / "alias")
    expected = tool.base.stamp(site.archive.stat())
    if failure == "replaced":
        site.archive.write_bytes(b"changed")
    code = ("publication" if failure in ("broken", "damaged") else
            "changed" if failure in ("replaced", "hardlink") else "backup")
    with pytest.raises(tool.base.Stop, match="^" + code + "$"):
        tool.baseline(site.archive, expected)
    assert not list(site.vault.glob(".transfer-check-*"))


@pytest.mark.parametrize("failure", ["v1", "version", "bool", "unexpected", "omitted", "invalid", "tampered"])
def test_earlier_or_malformed_receipts_are_refused_even_with_matching_hash(site, failure, monkeypatch):
    receipt = tool.run(site.step())
    args = site.step("target", receipt)
    old = json.loads(args.previous.read_bytes())
    if failure == "v1":
        old = old["transfer"]
    elif failure in ("version", "bool"):
        old["version"] = True if failure == "bool" else 1
    elif failure == "unexpected":
        old["extra"] = "private"
    elif failure == "omitted":
        del old["publications"]["exams"]
    elif failure == "invalid":
        old["publications"]["results"] = "B" * 64
    raw = json.dumps(old, indent=2).encode()
    args.previous.write_bytes(raw)
    if failure != "tampered":
        args.previous_sha256 = sha256(raw).hexdigest()
    spy = Mock()
    monkeypatch.setattr(tool, "review", spy)
    with pytest.raises(tool.base.Stop, match="^report$" if failure == "tampered" else "^edition$"):
        tool.run(args)
    spy.assert_not_called()
    assert not args.report.exists() and args.previous.read_bytes() == raw


@pytest.mark.parametrize("race", ["existing", "concurrent", "database", "archive"])
def test_changed_inputs_and_existing_reports_are_preserved(site, monkeypatch, race):
    args = site.step()
    if race == "existing":
        args.report.write_bytes(b"existing")
    else:
        def interrupt(unit):
            assert unit == "synthetic.service"
            if race == "concurrent":
                args.report.write_bytes(b"existing")
            elif race == "archive":
                site.archive.write_bytes(b"changed")
            else:
                (site.data / "new").write_bytes(b"changed")

        monkeypatch.setattr(tool.check, "stopped", interrupt)
    if race in ("existing", "concurrent"):
        with pytest.raises(tool.base.Stop, match="^report$"):
            tool.run(args)
        assert args.report.read_bytes() == b"existing"
    else:
        with pytest.raises(tool.base.Stop, match="^changed$"):
            tool.run(args)
        assert not args.report.exists()


@pytest.fixture
def kit(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    guide = root / "guide.md"
    guide.write_text("Ubuntu 이전 점검 2판\n")
    monkeypatch.setattr(builder, "DOC", guide)
    monkeypatch.setattr(builder.first, "releases", Mock())
    return root, root / (builder.KIT + ".zip")


def test_build_verify_and_run_the_exact_review_program_offline(kit, monkeypatch, capsys):
    root, zip_path = kit
    monkeypatch.chdir(root)
    for flag in ("--output", "--verify"):
        monkeypatch.setattr(sys, "argv", ["builder", "--media", ".", flag, zip_path.name])
        builder.main()
        assert capsys.readouterr().out.strip().split() == [sha256(zip_path.read_bytes()).hexdigest(), zip_path.name]
    assert builder.first.releases.call_count == 2
    assert zip_path.read_bytes() == builder.package()
    with ZipFile(zip_path) as archive:
        prefix = builder.KIT + "/"
        program = archive.read(prefix + builder.first.TOOL)
        expected = {builder.first.TOOL: program, "README.md": builder.DOC.read_bytes()}
        assert archive.namelist() == [prefix + k for k in sorted([*expected, "SHA256SUMS"])]
        assert archive.read(prefix + "SHA256SUMS") == "".join(
            f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(expected.items())).encode()
    with ZipFile(BytesIO(program)) as packed:
        assert packed.read("__main__.py") == Path(tool.__file__).read_bytes()
        assert packed.read("transfer_check.py") == Path(tool.check.__file__).read_bytes()
        assert packed.read("transfer_publications.py") == Path(tool.transfer_publications.__file__).read_bytes()
    executable = root / builder.first.TOOL
    executable.write_bytes(program)
    (root / "transfer_check.py").write_text("raise RuntimeError('unexpected local import')")
    output = subprocess.run([sys.executable, "-ISB", executable, "--help"], cwd=root,
                            capture_output=True, timeout=15, check=True)
    assert b"--previous-sha256" in output.stdout and b"restored" in output.stdout


@pytest.mark.parametrize("change", ["original", "manual", "file", "alias"])
def test_wrong_inputs_and_modified_bundle_never_overwrite_the_previous_issue(kit, change):
    root, path = kit
    builder.publish(root, path, False)
    if change == "original":
        builder.first.releases.side_effect = ValueError("media changed")
    if change == "manual":
        builder.DOC.write_text("changed")
    if change == "file":
        path.write_bytes(b"changed")
    if change == "alias":
        path = root / "link.zip"
        path.symlink_to(root / (builder.KIT + ".zip"))
    before = path.read_bytes()
    for verify in (True, False):
        with pytest.raises(ValueError):
            builder.publish(root, path, verify)
        assert path.read_bytes() == before
