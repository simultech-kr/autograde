"""Round-trip one synthetic Python class through the operator's offline update tool.

The caller owns the exclusive rehearsal lock, the fresh qa_run scratch area
and the verified distribution files. No existing installation is accepted.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_rubric_installation as kit
from check_installed_class import _course
import institution_capacity as ide
from institution_capacity_export import verify_exports
from institution_web_capacity import WebSeat
from mixed_class import _result
from restore_artifacts import verify_sources
from restore_class import _download
from scripts.portal_update.progress_release import INSTALLERS
from scripts.qa_files import _read


STUDENT = "990001"


def _fingerprint(root):
    """Hash the stopped main databases only when no writes await checkpoint."""
    names = ["pilot.csv", "config/nginx.conf", "deployment.json"]
    for name in ("data/state.sqlite3", "data/rubric-catalog.sqlite3"):
        for suffix in ("-wal", "-journal"):
            pending = root / (name + suffix)
            assert not pending.exists() or pending.stat().st_size == 0
        names.append(name)
    return {name: sha256((root / name).read_bytes()).digest() for name in names}


def _invoke(app, args, operation, backup=None, *, stale=False):
    cmd = [sys.executable, "-ISB", args.updater, "--root", app.root, "--installer", args.target, operation]
    if backup:
        path, _, digest = backup
        cmd.extend(["--backup", path, "--backup-sha256", digest])
    proc = subprocess.run(cmd, env=app.env, cwd=app.stage, capture_output=True, timeout=1200)
    if stale:
        refusal = json.loads(proc.stderr)
        assert proc.returncode != 0 and refusal["ok"] is False
        assert "백업" in refusal["message"] or "backup" in refusal["message"].lower()
        return
    if proc.returncode:
        reason = json.loads(proc.stderr)["message"]
        raise RuntimeError(f"Offline {operation} failed ({proc.returncode}) · {reason}")
    answer = json.loads(proc.stdout)
    assert answer["ok"] is True
    return answer["result"]


def _manifest(target, edition, *, installers=INSTALLERS):
    archive = _read(target, 34 << 20)
    assert sha256(archive).hexdigest() == installers[edition, 2]
    with ZipFile(BytesIO(archive)) as package:
        entry = package.getinfo(edition + ".tar.gz")
        assert entry.file_size <= 32 << 20
        digest = sha256(package.read(entry)).hexdigest()
    files = kit.verified_server(BytesIO(archive), edition, digest)
    return json.loads(files["source/.autograde-source-manifest.json"])


def _use_installed(app, expected):
    # Installation initially invokes deploy.py from the *unpacked* old kit.
    # Run subsequent starts, checks and backups with the actual installed CLI.
    app.source = app.root / "source"
    app.profile = app.root / "deployment.json"
    app.entry = [sys.executable, "-B", app.source / "scripts/deploy/deploy.py"]
    app.manifest = json.loads((app.source / ".autograde-source-manifest.json").read_bytes())
    assert app.manifest == expected
    installation = json.loads(app.profile.read_bytes())["installation_id"]
    app.release = installation + "-" + sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()[:16]
    kit._check_release(app.root, app.source, app.release, app.env)
    assert app.invoke("status")["running"] is False


def _switch(app, args, expected, *, rollback=False, students=1):
    operation = "rollback" if rollback else "upgrade"
    receipts = students * (2 if rollback else 1)
    stale = None if rollback else app.backup(0, receipts=receipts)
    backup = app.backup(0, receipts=receipts)
    saved = _fingerprint(app.root)

    def program():
        folder = (app.root / "source").stat()
        return folder.st_dev, folder.st_ino, (app.root / "installation.json").read_bytes()

    original = program()
    plan = _invoke(app, args, operation + "-plan")
    assert plan["status"] == operation + "-available"
    assert program() == original and _fingerprint(app.root) == saved
    if stale:
        assert stale[0] != backup[0] and stale[-1] != backup[-1]
        _invoke(app, args, operation, stale, stale=True)
        assert program() == original and _fingerprint(app.root) == saved
    changed = _invoke(app, args, operation, backup)
    assert changed["status"] == ("rolled-back" if rollback else "upgraded")
    assert changed["backup_checks"] == 2 and changed["preservation"]["submission_receipts"] == receipts
    assert program() != original and _fingerprint(app.root) == saved
    _use_installed(app, expected)
    if not rollback:
        installed = program()
        for verb in ("upgrade-plan", "upgrade"):
            assert _invoke(app, args, verb)["status"] == "up-to-date"
            assert program() == installed and _fingerprint(app.root) == saved
    assert sha256(backup[0].read_bytes()).hexdigest() == backup[-1]
    return dict(status=changed["status"], backup_checks=changed["backup_checks"],
                receipts=receipts, configuration_and_databases_unchanged=True, runtime_verified=True)


def _submit(demo, seat, trial, bundles, source, score, prior=None):
    sid, result = demo["submit"](seat.client, trial.assignment, bundles, source)
    digest = result["source_sha256"]
    ide._verify(seat, trial.course, trial.assignment, sid, digest, score, prior, result, STUDENT)
    return sid, score, digest, source


def _history(seat, trial, attempts):
    scope = f"/student/api/course/{trial.course}/assignments/{trial.assignment}"
    browser = WebSeat(seat.portal, seat.csrf, scope, "", "")
    prior = attempts[0] if len(attempts) == 2 else None
    _result(trial, browser, STUDENT, 0, attempts[-1], prior)
    for record in attempts:
        _download(browser, trial, record)


def exercise(app, args):
    if (not __debug__ or os.getuid() == 0 or app.root != app.stage / "server"
            or not app.stage.name.startswith("ag-setup-") or app.stage.resolve(strict=True) != app.stage
            or os.path.lexists(app.root) or not all(p.is_absolute() for p in (args.updater, args.target))
            or [app.web.public_base_url, app.api.public_base_url] != [f"https://127.0.0.1:{p}" for p in app.ports]):
        raise ValueError("A new private rehearsal installation and two loopback HTTPS endpoints are required")
    original = app.manifest
    edition = app.log["operator_zip"]
    assert app.log["archive_sha256"] == INSTALLERS[edition, 1]
    target = _manifest(args.target, edition)
    assert original != target
    demo = runpy.run_path(str(kit.ROOT / "scripts/demo_python_class.py"))
    owner, password = (secrets.token_urlsafe(26) for _ in range(2))
    app.install()
    app.accounts(owner, password)
    work = app.source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (work / "starter/main.py").read_bytes()}
    full = (work / "instructor/solution.py").read_bytes()
    partial = (work / "instructor/partial.py").read_bytes()
    bundles = kit.BundleStore(app.stage / "client")
    with app.serving():
        teacher, base, course = _course(app, demo, owner, password)
        pin = kit.enroll_one(demo, teacher, course, STUDENT)
        assignment = demo["publish"](teacher, base, course, kit._assignment_admin(app.root, args.image))
        trial = SimpleNamespace(course=course, assignment=assignment)
        seat = ide._connect(demo, starter, app.web, app.api, course, STUDENT, pin, assignment)
        first = _submit(demo, seat, trial, bundles, full, 100)
        ide._logout(seat)
    print("Original class and first score verified", flush=True)
    upgrade = _switch(app, args, target)
    with app.serving():
        teacher, _ = kit._login(demo, app.web, "faculty", password)
        seat = ide._connect(demo, starter, app.web, app.api, course, STUDENT, pin, assignment)
        _history(seat, trial, [first])
        second = _submit(demo, seat, trial, bundles, partial, 60, first)
        roster = {STUDENT: [first, second]}
        verify_exports(teacher, course, assignment, roster)
        ide._logout(seat)
    before = verify_sources(kit._assignment_admin(app.root, args.image), trial, roster)
    print("Updated class, resubmission and previous best verified", flush=True)
    rollback = _switch(app, args, original, rollback=True)
    assert verify_sources(kit._assignment_admin(app.root, args.image), trial, roster) == before
    with app.serving():
        teacher, _ = kit._login(demo, app.web, "faculty", password)
        portal, csrf = ide._login(demo, app.web, STUDENT, pin)
        seat = SimpleNamespace(portal=portal, csrf=csrf)
        _history(seat, trial, roster[STUDENT])
        verify_exports(teacher, course, assignment, roster)
        ide._logout_portal(seat)
    app.backup(0, receipts=2)
    assert app.invoke("status")["running"] is False
    kit.check_ports()
    print("Restored program, both grades, source downloads and exports verified", flush=True)
    return dict(synthetic=True, students=1, submissions=2, latest_score=60, previous_best=100,
                upgrade=upgrade, rollback=rollback, student_source_downloads=3, originals_matched=True,
                instructor_exports=["latest", "best"], stale_backup_rejected=True, up_to_date_verified=True,
                final_backup_receipts=2, stopped=True)


def run_rehearsal(description, installers, package, exercise_class):
    """Use the same loopback, media and disposable-directory checks for both reviewed pairs."""
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    for key in ("archive", "target", "offline", "updater", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--operator", choices=("standard", "google"), required=True)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    if not __debug__ or not os.getuid() or not re.fullmatch(r"[a-z0-9][a-z0-9./:_-]{1,439}@sha256:[0-9a-f]{64}", args.image):
        parser.error("검증문이 켜진 일반 사용자 환경과 로컬 채점 이미지 지문이 필요합니다.")
    for key in ("archive", "target", "offline", "updater"):
        setattr(args, key, getattr(args, key).absolute())
    out = args.output.absolute()
    if (out.resolve(strict=False) != out or out.exists() or len(os.fsencode(out)) > 42
            or any(out.is_relative_to(p.resolve()) for p in (kit.ROOT, args.offline, kit.ROOT.parent / "output"))):
        parser.error("설치 및 캐시 밖의 짧은 새 시험 경로를 지정하세요.")
    args.sha256 = installers[args.operator, 1]
    expected = package()
    assert _read(args.updater, 1 << 20) == expected
    assert sha256(_read(args.target, 34 << 20)).hexdigest() == installers[args.operator, 2]
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(out, kit.ROOT.parent / "output") as (work, log):
        stage = work / "ag-setup-progress"
        stage.mkdir(mode=0o700)
        app = kit.Installation(stage, args, log)
        result = exercise_class(app, args)
        assert _read(args.updater, 1 << 20) == expected
        for i, path in enumerate((args.archive, args.target), 1):
            assert sha256(_read(path, 34 << 20)).hexdigest() == installers[args.operator, i]
        log.update(result, updater_sha256=sha256(expected).hexdigest(), target_sha256=installers[args.operator, 2],
                   temporary_file_bytes=sum(p.lstat().st_size for p in work.rglob("*") if p.is_file() and not p.is_symlink()),
                   passed=True, production_approved=False)


def main():
    from scripts.build_progress_update import package
    run_rehearsal(__doc__, INSTALLERS, package, exercise)


if __name__ == "__main__":
    os.umask(0o077)
    main()
