"""Install the reviewed pair one at a time; check scoped readiness and real grading on loopback."""
from argparse import ArgumentParser
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import subprocess
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_gradebook_baseline as baseline
import check_portal_packages as packages
import check_rubric_installation as kit
from check_installed_shared_seat import IMAGE
from check_mac_pair import _size
import institution_capacity as ide
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from scripts.qa_files import _cli_path, _read

PROOF = ROOT / "docs/testing/assets/grade178"
PIN = "8ace802cfd512ea53d153d081f3be16247d383f07d5c834dafd883bf7a792b2e"
REVISION = "e0d6c0c18db4c14b065286a0d9cf7e67683846bb"
STATUS = "/instructor/operations/readiness"


def checked(media):
    """Reconcile both candidate ZIPs and the archived predecessor with the build-for-test record."""
    old = baseline._media_inputs(media)
    root = media / ("Autograde-Portal-Review-" + REVISION[:12]) / "candidate"
    pins = packages.candidate.verify(root, PIN)
    proof = json.loads(_read(PROOF / "packages/summary.json", 8192))
    assert proof["candidate_sha256"] == PIN and proof["source_commit"] == REVISION
    assert proof["production_approved"] is False and proof["passed"] is proof["scratch_removed"] is True
    source = baseline.release.snapshot
    files = source._pinned(root, "source", {"inputs.json": 2 << 20, "server.bundle": 80 << 20}, pins["source"])
    data = json.loads(files["inputs.json"])
    expected = {**data["inputs"]["build"], **data["inputs"]["installation"]}
    assert expected.keys() == old.keys() and {k for k in old if old[k] != expected[k]} == baseline.CHANGED
    assert data["inputs_sha256"] == proof["inputs_sha256"] == sha256(
        json.dumps(data["inputs"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    source._inspect(files["server.bundle"], REVISION, data["inputs_sha256"], expected)
    metadata = json.loads(_read(root / "portal/release.json", 8192))
    assert metadata["source_commit"] == REVISION and metadata["modified"] is metadata["production_approved"] is False
    for edition in packages.EDITIONS:
        entry = metadata["editions"][edition]
        raw = _read(root / "portal" / f"Autograde-Portal-{edition}.zip", 34 << 20)
        pin = sha256(raw).hexdigest()
        assert pin == entry["zip_sha256"]
        files = packages.verified_server(BytesIO(raw), edition, entry["server_sha256"])
        matched = packages.compare(files, data["inputs"]["installation"])
        assert dict(matched, zip_sha256=pin) == proof["editions"][edition]
    assert packages.candidate.verify(root, PIN) == pins
    return root, proof


def _section(app, demo, owner, faculty):
    admin, account = kit._login(demo, app.web, "owner", owner)
    assert account == "/instructor/account"
    field = demo["field"]
    setup = admin.request(account + "/mfa", form=dict(csrf=field(admin.request(account), "csrf")))
    seed = re.search(rb"<code>([A-Z2-7]{32})</code>", setup)[1].decode()
    codes = admin.request(account + "/mfa/confirm", form=dict(
        csrf=field(setup, "csrf"), factor=kit.totp(seed, int(time.time()) // 30)))
    assert codes.count(b"RC-") == 8
    csrf = field(admin.request("/instructor/admin"), "csrf")
    base = admin.request("/instructor/courses", expected=(303,), form=dict(
        csrf=csrf, code="py101", name="Python 입문", year=str(date.today().year),
        semester="2", section="01", description="준비 점검 모의 수업"))
    key = base.split("/")[2]
    assert base == f"/courses/{key}/instructor"
    kit._start_course(admin, base, csrf)
    stranger, _ = kit._login(demo, app.web, "faculty", faculty)
    stranger.request(base, expected=(404,))
    subprocess.run([*app.identity(), "grant", "--username", "faculty", "--course", key],
                   check=True, cwd=app.root, env=app.env, capture_output=True, timeout=30)
    teacher, _ = kit._login(demo, app.web, "faculty", faculty)
    return admin, teacher, base, key


def _notice(client, base):
    html = client.request(base).decode()
    assert html.count('data-testid="course-service-check"') == 1
    return html.partition('data-testid="course-service-check"')[2].partition('</aside>')[0]


def _check(app, demo, admin, teacher, base):
    assert '점검 전' in _notice(teacher, base)
    teacher.request(STATUS + "/status", expected=(403,))
    page = admin.request("/instructor/operations")
    assert b'name="python_check"' in page
    assert admin.request(STATUS, expected=(303,), form=dict(
        csrf=demo["field"](page, "csrf"), python_check="yes")) == "/instructor/operations#classroom-readiness"
    deadline = time.monotonic() + 100
    while True:
        report = admin.request(STATUS + "/status")
        if not report["checking"]:
            break
        assert time.monotonic() < deadline
        time.sleep(.3)
    checks = {c["id"]: c for c in report["checks"]}
    assert all(checks[k]["state"] == "ok" for k in ("workers", "next", "portal", "validation", "exports"))
    assert "정답 100점, 오답 0점" in checks["validation"]["summary"]
    # The local test certificate lasts two hours. The warning must survive
    # projection even when the services and actual grading work correctly.
    assert checks["external"]["state"] == "warning" and "14일 이내" in checks["external"]["summary"]
    notice = _notice(teacher, base)
    assert '확인 필요' in notice and '외부 접속·제출 경로' in notice
    assert not any(item in notice for item in ('점검 통과', '채점 지연', '저장 공간', '제출 기록',
        '미확인', '/instructor/operations', '127.0.0.1', 'GiB', 'https://', '14일 이내'))
    assert '/instructor/operations#classroom-readiness' in _notice(admin, base)
    assert 0 < int(re.search(r'data-lesson-fresh-ms="(\d+)"', notice)[1]) <= 300000
    app.log.update(mfa=True, teacher_scoped=True, privileged_status_denied=True, ttl_present=True,
                   python_validation=[100, 0], external_certificate_warning=True, worker_card="ok")
    print("Verified scoped submission check", flush=True)


def _lesson(app):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    owner, faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.install()
    app.accounts(owner, faculty)
    with app.serving():
        admin, teacher, base, course = _section(app, demo, owner, faculty)
        _check(app, demo, admin, teacher, base)
        student = "990001"
        pin = kit.enroll_one(demo, teacher, course, student)
        task = demo["publish"](teacher, base, course, kit._assignment_admin(app.root, IMAGE))
        root = app.source / "src/autograde/workshops/python_bicycle"
        starter = {"main.py": (root / "starter/main.py").read_bytes()}
        seat = ide._connect(demo, starter, app.web, app.api, course, student, pin, task)
        store = kit.BundleStore(app.stage / "client")
        previous = None
        for filename, score in (("solution.py", 100), ("partial.py", 60)):
            source = (root / "instructor" / filename).read_bytes()
            sid, result = demo["submit"](seat.client, task, store, source)
            ide._verify(seat, course, task, sid, result["source_sha256"], score, previous, result, student)
            previous = sid, score
        ide._logout(seat)
    app.backup(0, receipts=2)
    app.log.update(latest=60, previous_best=100, backup_receipts=2, stopped=True)


def run(args):
    root, proof = checked(args.media)
    dest = args.output
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
            or dest.parent.resolve(strict=True) != dest.parent or os.path.lexists(dest)
            or dest.parent.stat().st_uid != os.getuid() or dest.parent.stat().st_mode & 0o077
            or dest.is_relative_to(args.offline.resolve())):
        raise ValueError("새 전용 모의 수업 경로가 필요합니다.")
    args.image = IMAGE
    args.archive = root / "portal" / f"Autograde-Portal-{args.operator}.zip"
    args.sha256 = proof["editions"][args.operator]["zip_sha256"]
    RunnerImageAvailabilityChecker().check(normalize_runner_image(IMAGE))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        app = kit.Installation(stage, args, log)
        assert log["google_available"] is (args.operator == "google") and log["source_commit"] == REVISION
        _lesson(app)
        assert checked(args.media) == (root, proof)
        log.update(passed=True, synthetic=True, local_https=True, production_approved=False, bytes=_size(stage))
    summary = json.loads(_read(dest / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(stage)
    else:
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert _size(stage) == 0 and all(p.is_dir() and not p.is_symlink() for p in stage.rglob("*"))
    print("Verified", args.operator, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--operator", choices=packages.EDITIONS)
    cli.add_argument("--offline", type=_cli_path)
    cli.add_argument("--output", type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Apple Silicon 개발 Mac에서 일반 계정으로 Python 3.12 -IB를 사용하세요.")
    os.umask(0o077)
    try:
        if not any((args.operator, args.offline, args.output)):
            checked(args.media)
            print("Verified source and both installers", REVISION[:12])
        elif all((args.operator, args.offline, args.output)):
            run(args)
        else:
            cli.error("설치 시험에는 --operator, --offline, --output을 모두 지정하세요.")
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
