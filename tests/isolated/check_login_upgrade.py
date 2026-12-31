"""Rehearse the login update on a fresh, disposable 40-seat HTTPS installation.

Uses only the two reviewed installers, the matching offline updater and
synthetic accounts. Never takes a live server, credentials or a course ID.
"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
from pathlib import Path
import runpy
import secrets
import subprocess
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_rubric_installation as kit
import check_progress_upgrade as update
import institution_capacity as ide
from institution_capacity_export import verify_exports
from institution_web_capacity import WebSeat
from mixed_class import _result
from python_class_load import _answers, _setup_seats
from relocation_class import _owner_enrollment
from restore_artifacts import verify_sources
from restore_class import _download
from scripts.portal_update import login_release as release


N = 40


def _owner(demo, web, password, seed, last):
    """The previous MFA step may be in the same time bucket on a fast host."""
    while int(time.time()) // 30 <= last:
        time.sleep(.25)
    owner = demo["Browser"](web)
    login = owner.request("/instructor/login")
    counter = int(time.time()) // 30
    assert owner.request("/instructor/login", expected=(303,), form=dict(
        csrf=demo["field"](login, "csrf"), username="owner", password=password,
        factor=kit.totp(seed, counter))) == "/instructor"
    return owner, counter


def _metrics(owner, teacher, *, upgraded):
    path = "/instructor/operations"
    teacher.request(path + "/status", expected=(403,))
    status = owner.request(path + "/status")
    assert status["schema"] == "autograde-operations-board-v1"
    html = owner.request(path)
    assert (b'data-ops-group="student_login_requests"' in html) is upgraded
    rows = status["overview"].get("student_login_requests")
    if not upgraded:
        assert rows is None
        return None
    labels = ["로그인 성공 (200)", "요청 거부 (429 외 4xx)", "시도 제한 (429)",
              "인증 혼잡 (503)", "기타 서버 혼잡 (503)", "그 밖의 응답"]
    assert rows == [[label, f"{N if i == 0 else 0}건"] for i, label in enumerate(labels)]
    assert all(label.encode() in html for label in labels)
    keys = ("succeeded", "rejected", "limited", "auth_busy", "service_busy", "failed")
    return dict(zip(keys, (int(row[1][:-1]) for row in rows), strict=True))


def _history(trial, seats, roster, *, rolled_back=False):
    scope = f"/student/api/course/{trial.course}/assignments/{trial.assignment}"
    keys = list(roster)

    def check(i, key, seat):
        attempts = roster[key]
        assert len(attempts) == (2 if rolled_back else 1)
        browser = WebSeat(seat.portal, seat.csrf, scope, "", "")
        _result(trial, browser, key, i, attempts[-1], attempts[0] if rolled_back else None)
        for row in attempts:
            _download(browser, trial, row)
        if rolled_back:
            _download(browser, trial, roster[keys[(i + 1) % N]][0], denied=True)

    # Source export deliberately has a lower concurrency cap than login.
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(check, range(N), keys, seats))


def _installed(app, expected):
    wheel, = (app.root / "source/release").glob("*.whl")
    digest = sha256(wheel.read_bytes()).hexdigest()
    assert digest == expected["release/" + wheel.name]
    return digest


def exercise(app, args, *, graded_logins=None):
    if (not __debug__ or os.getuid() == 0 or app.root != app.stage / "server"
            or not app.stage.name.startswith("ag-setup-") or app.stage.resolve(strict=True) != app.stage
            or os.path.lexists(app.root) or not all(p.is_absolute() for p in (args.updater, args.target))
            or [app.web.public_base_url, app.api.public_base_url] != [f"https://127.0.0.1:{p}" for p in app.ports]):
        raise ValueError("Expected a fresh loopback-only installation")
    ide._guard(app.web, app.api, app.root / "data", N)
    help_text = subprocess.check_output([sys.executable, "-ISB", args.updater, "--help"], timeout=30,
                                        cwd=app.stage, env=app.env).decode()
    assert release.COMMITS[2][:12] in help_text and "recover-upgrade" in help_text
    original = app.manifest
    assert app.log["archive_sha256"] == release.INSTALLERS[args.operator, 1]
    target = update._manifest(args.target, args.operator, installers=release.INSTALLERS)
    assert original != target
    demo = runpy.run_path(str(kit.ROOT / "scripts/demo_python_class.py"))
    owner, password = (secrets.token_urlsafe(26) for _ in range(2))
    app.install()
    app.accounts(owner, password)
    assert _installed(app, original) == app.log["wheel_sha256"]
    starter = {"main.py": (app.source / "src/autograde/workshops/python_bicycle/starter/main.py").read_bytes()}
    pins = ide._roster(N, None)
    sources = _answers(N)
    roster = {key: [] for key in pins}
    logins, panels = [], []

    def enter(teacher, operator, *, upgraded=False, rolled_back=False):
        def connect(web, api, course, student, pin, assignment):
            if not rolled_back:
                return ide._connect(demo, starter, web, api, course, student, pin, assignment)
            portal, csrf = ide._login(demo, web, student, pin)
            return SimpleNamespace(portal=portal, csrf=csrf)
        seats, _ = _setup_seats(connect, app.web, app.api, trial.course, trial.assignment, pins, True)
        assert len(seats) == N
        logins.append(len(seats))
        counts = _metrics(operator, teacher, upgraded=upgraded)
        panels.append(counts is not None)
        print("Verified concurrent logins and operations panel", len(seats), panels[-1], flush=True)
        return seats, counts

    with app.serving():
        teacher, base, course, seed = _owner_enrollment(app, demo, owner, password)
        last = int(time.time()) // 30
        admin = kit._assignment_admin(app.root, args.image)
        ide._enroll(demo, teacher, app.web, course, pins)
        assignment = demo["publish"](teacher, base, course, admin)
        trial = SimpleNamespace(course=course, assignment=assignment)
        operator, last = _owner(demo, app.web, owner, seed, last)
        seats, _ = enter(teacher, operator)
        ide._wave(admin, trial, seats, roster, sources, False)
        for seat in seats:
            ide._logout(seat)
    print("Original scores verified", flush=True)
    upgrade = update._switch(app, args, target, students=N)
    target_wheel = _installed(app, target)
    assert target_wheel != app.log["wheel_sha256"]
    with app.serving():
        teacher, _ = kit._login(demo, app.web, "faculty", password)
        operator, last = _owner(demo, app.web, owner, seed, last)
        seats, counts = enter(teacher, operator, upgraded=True)
        _history(trial, seats, roster)
        admin = kit._assignment_admin(app.root, args.image)
        if graded_logins is None:
            ide._wave(admin, trial, seats, roster, sources, True)
        else:
            overlap = graded_logins(app, demo, admin, trial, seats, roster, pins, sources, operator, teacher)
        verify_exports(teacher, course, assignment, roster)
        for seat in seats:
            ide._logout(seat)
    before = verify_sources(admin, trial, roster)
    assert before["receipts"] == before["published"] == before["archives"] == 2 * N
    print("Updated class, resubmissions, histories and exports verified", flush=True)
    rollback = update._switch(app, args, original, rollback=True, students=N)
    assert _installed(app, original) == app.log["wheel_sha256"]
    assert verify_sources(kit._assignment_admin(app.root, args.image), trial, roster) == before
    with app.serving():
        teacher, _ = kit._login(demo, app.web, "faculty", password)
        operator, _ = _owner(demo, app.web, owner, seed, last)
        seats, _ = enter(teacher, operator, rolled_back=True)
        _history(trial, seats, roster, rolled_back=True)
        verify_exports(teacher, course, assignment, roster)
        for seat in seats:
            ide._logout_portal(seat)
    app.backup(0, receipts=2 * N)
    assert app.invoke("status")["running"] is False
    kit.check_ports()
    improved = sum(first[1] < second[1] for first, second in roster.values())
    assert improved == N // 2
    print("Restored program, latest and best scores, originals and exports verified", flush=True)
    result = dict(synthetic=True, students=N, submissions=2 * N, improved=improved, regressed=N - improved,
                  upgrade=upgrade, rollback=rollback, student_source_downloads=3 * N, originals_matched=True,
                  instructor_exports=["latest", "best"], stale_backup_rejected=True, up_to_date_verified=True,
                  final_backup_receipts=2 * N, stopped=True, cross_student_denials=N, login_successes=logins,
                  login_panel=panels, updated_counts=counts, target_wheel_sha256=target_wheel, cli_help=True)
    if graded_logins is not None:
        result["overlap"] = overlap
    return result


if __name__ == "__main__":
    from scripts.build_progress_update import package

    os.umask(0o077)
    update.run_rehearsal(__doc__, release.INSTALLERS, lambda: package(release), exercise)
