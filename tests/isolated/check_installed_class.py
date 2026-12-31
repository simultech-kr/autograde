"""Exercise installed Python server editions over local TLS, using only synthetic classes."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import stat
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_rubric_installation as kit
from institution_capacity import _connect, _verify, _wait
from python_class_load import _answers
from scripts.qa_files import _read

PREVIOUS = "081778b0ff230fe40bc63cee947bb6fdc1bd84d4f6a083efb1188d2f18c09e3f"


def _stored(root, digest):
    assert re.fullmatch("sha256:[a-f0-9]{64}", digest)
    raw = digest[7:]
    return root / "data/bundles/sha256" / raw[:2] / raw


def _reject_duplicate(root, seat, assignment, accepted, other):
    route = f"/v1/assignments/{assignment}/submissions"
    body, fingerprint, key = accepted
    second, declined, _ = other
    original = _stored(root, fingerprint)
    extra = _stored(root, declined)
    assert original.is_dir() and not extra.exists() and body != second
    denied = seat.client.request(route, archive=second, idempotency_key=key, expected=(409,))
    assert denied["error"]["code"] == "idempotency_conflict"
    assert original.is_dir() and not list((root / "data/bundles").glob(".incoming-*"))
    return extra.exists()


def _course(app, demo, owner, password):
    guest, _ = kit._login(demo, app.web, "faculty", password)
    base, course = kit._open_section(app, demo, owner, guest)
    teacher, _ = kit._login(demo, app.web, "faculty", password)
    return teacher, base, course


def _baseline(app, demo, owner, password):
    assert app.log["archive_sha256"] == PREVIOUS and app.log["operator_zip"] == "standard"
    with app.serving():
        teacher, base, course = _course(app, demo, owner, password)
        admin = kit._assignment_admin(app.root, app.log["image"])
        student = "990001"
        pin = kit.enroll_one(demo, teacher, course, student)
        assignment = demo["publish"](teacher, base, course, admin)
        code = app.source / "src/autograde/workshops/python_bicycle/starter/main.py"
        seat = _connect(demo, {"main.py": code.read_bytes()}, app.web, app.api, course, student, pin, assignment)
        inputs = _answers(1)
        body, fingerprint, key = inputs[0][0]
        route = f"/v1/assignments/{assignment}/submissions"
        first = seat.client.request(route, archive=body, idempotency_key=key, expected=(202,))
        sid = first["submission"]["submission_id"]
        retained = _reject_duplicate(app.root, seat, assignment, inputs[0][0], inputs[1][0])
        assert retained, "Old release did not reproduce the rejected upload"
        result = _wait(seat.client, sid, 0)
        _verify(seat, course, assignment, sid, fingerprint, 60, None, result, student)
        rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
        assert len(rows) == 1 and rows[0].submission_count == 1
        app.log.update(rejected_upload_persisted=retained, submissions=1, official_score=60,
                       baseline_only=True, admission_check_passed=False)
        print("Baseline observed, discarded upload persisted:", retained, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operator", choices=("standard", "google"), required=True)
    for arg in ("archive", "offline", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--image", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--baseline", action="store_true", help="Reproduce the earlier standard ZIP's rejected upload.")
    mode.add_argument("--replacement", action="store_true", help="Restore into a new --for-restore installation.")
    args = parser.parse_args()
    args.archive, args.offline, out = args.archive.absolute(), args.offline.absolute(), args.output.absolute()
    if (not __debug__ or os.getuid() == 0 or not re.fullmatch("[0-9a-f]{64}", args.sha256)
            or not re.fullmatch(r"[a-z0-9][a-z0-9./:_-]{1,439}@sha256:[0-9a-f]{64}", args.image)
            or not out.parent.is_dir() or out.parent.resolve() != out.parent or os.path.lexists(out)
            or any(out.is_relative_to(p.resolve()) for p in (kit.ROOT, args.offline, args.archive.parent,
                                                               kit.ROOT.parent / "output"))
            or len(os.fsencode(out / "work-xxxxxxxx/ag-setup-run/server/run/control.sock")) > 100):
        parser.error("일반 계정, 격리 시험 이미지, 별도 ZIP 지문과 원본 밖의 짧은 새 출력 경로를 확인하세요.")
    if args.baseline and (args.sha256 != PREVIOUS or args.operator != "standard"):
        parser.error("이전 표준판의 지문을 확인하세요.")
    os.umask(0o077)
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(out, kit.ROOT.parent / "output") as (work, log):
        stage = work / "ag-setup-run"
        stage.mkdir(mode=0o700)
        app = kit.Installation(stage, args, log)
        owner, password = (secrets.token_urlsafe(26) for _ in range(2))
        demo = runpy.run_path(str(kit.ROOT / "scripts/demo_python_class.py"))
        app.install()
        app.accounts(owner, password)
        if args.baseline:
            _baseline(app, demo, owner, password)
        else:
            from mixed_class import exercise
            exercise(app, demo, owner, password, replacement=args.replacement)
        kit.check_ports()
        assert sha256(_read(args.archive, 34 << 20)).hexdigest() == args.sha256
        total = sum(s.st_size for p in work.rglob("*") if stat.S_ISREG((s := p.lstat()).st_mode))
        log.update(passed=True, synthetic=True, production_approved=False, temporary_file_bytes=total)
    assert json.loads(_read(out / "summary.json", 128 << 10)) == dict(log, scratch_removed=True)
    print("Baseline reproduced and cleaned" if args.baseline else "Verified and cleaned", flush=True)


if __name__ == "__main__":
    main()
