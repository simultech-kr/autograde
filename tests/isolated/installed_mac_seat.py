"""Opt-in, disposable IDE + portal trial. Entry point: check_rubric_installation.py.

Use only synthetic accounts on the local installed classroom and its short-lived CA.
Never point the packaged editor at a real student's data or the regular lab profile.
"""
from contextlib import contextmanager, nullcontext
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

from check_rubric_installation import ROOT, _assignment_admin, _login, _open_section
from institution_capacity import enroll_one, _login as student_login
from seat_polling import Polling
import test_python_mac_desktop as desktop
from test_mac_seat_turnover import workbench, check_terminal


def _pin(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _issue(portal, app, course, student, assignment):
    path = "/student/api/course/" + course
    current = portal.request(path)["result"]
    assert current["student_key"] == student and current["course"]["course_key"] == course
    issued = portal.request(path + "/claims", form=dict(
        assignment_id=assignment, csrf=current["csrf"], request_id=secrets.token_hex(16)))["result"]
    claim = issued["claim"]
    assert issued["student_key"] == student and claim["assignment_id"] == assignment
    assert claim["api_url"] == app.api.public_base_url
    return claim["code"]


def _portal(portal, course, student, assignment):
    scope = f"/student/api/course/{course}/assignments/{assignment}"
    result = portal.request(scope)["result"]
    assert result["student_key"] == student and result["assignment_scope"] == assignment
    assert result["course"]["course_key"] == course
    latest, = result["overview"]["latest"]
    assert latest["assignment_id"] == assignment
    return latest


def _compare(page, portal, course, student, assignment, receipt, expected, best, rows, folder):
    selected = _portal(portal, course, student, assignment)
    assert (selected["submission_id"], selected["score"]) == (receipt, expected)
    assert (selected["previous_best_id"], selected["previous_best_score"]) == (best or (None, None))
    assert re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", selected["code_version"])
    card = desktop._until(page, lambda: desktop._visible(page, ".result .scores"), "score panel")
    labels = ["이번 제출 점수"] + (["이전 제출 중 최고점"] if best else [])
    values = [f"{expected} / 100점"] + ([f"{best[1]} / 100점"] if best else [])
    assert card.locator("dt").all_inner_texts() == labels and card.locator("dd").all_inner_texts() == values
    # Keep only the two public fields, never paths, student names or receipt numbers.
    name = f"score-{len(rows) + 1}.png"
    assert card.inner_text().split() == " ".join(a + " " + b for a, b in zip(labels, values)).split()
    raw = card.screenshot(timeout=10_000)
    with (folder / name).open("xb") as stream:
        stream.write(raw)
    assert _pin(folder / name) == sha256(raw).hexdigest()
    rows.append(dict(seat="A" if student == "990001" else "B", score=expected,
                     previous_best=best[1] if best else None, capture=name, sha256=sha256(raw).hexdigest()))
    print("IDE = portal", rows[-1]["seat"], expected, rows[-1]["previous_best"], flush=True)


def _dashboard(admin, course, assignment, history):
    rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
    assert len(rows) == 2 and {r.student_key for r in rows} == set(history)
    for row in rows:
        attempts = history[row.student_key]
        assert row.submission_count == len(attempts)
        if attempts:
            assert (row.latest_submission_id, row.latest_score) == attempts[-1]


def _ledgers(admin):
    # Even a redundant upload adds a replay key. A read-only restore and close
    # must preserve the entire ledger, including those keys.
    db = admin.state.database
    return {index.parent.name: _pin(index)
            for index in (db.parent / (db.name + ".learning-checkpoints")).glob("*/index.json")}


def _home(page):
    page.locator(".tab[role=tab]").filter(has_text="Autograde 학습 홈").first.click()


def _save_unsubmitted(page, editor, entry, data):
    # The save button itself must persist a dirty editor, with no Cmd+S.
    desktop._edit(page, editor, data)
    assert entry.read_text().strip() != data.strip()
    _home(page)
    status = 'aside[aria-label="작업 코드 자동 저장"] [role=status]'
    desktop._action(page, "button[data-action=checkpointSave]:enabled")
    desktop._until(page, lambda: entry.read_text().strip() == data.strip(), "unsaved editor flush", seconds=10)

    def acknowledged():
        block = desktop._visible(page, status)
        if not block:
            return None
        text = block.inner_text()
        if "서버 저장 확인됨" in text:
            return re.search(r"서버 보관 v(\d+) \([a-zA-Z0-9_-]+, SHA-256 ([a-f0-9]{12})\)", text)
        return None

    saved = desktop._until(page, acknowledged, "immediate working copy receipt", seconds=12)
    return saved[1], saved[2], entry.read_bytes()


def _open_assignment_tools(page):
    # Dismissing the recovery modal returns focus to the editor. Wait for
    # the home tab's new, enabled document, not a webview being torn down.
    from playwright.sync_api import Error
    last = None
    since = time.monotonic()

    def ready():
        nonlocal last, since
        for frame in page.frames:
            try:
                nonce = frame.evaluate("""() => {
                    const button = document.querySelector('button[data-action=checkpointSave]:enabled');
                    if (!button?.getClientRects().length || document.readyState !== 'complete') return null;
                    return button.closest('main').dataset.nonce;
                }""")
            except Error as error:
                if frame.is_detached() or "Execution context was destroyed" in str(error):
                    continue
                raise
            if nonce:
                if last != nonce:
                    last, since = nonce, time.monotonic()
                return frame if time.monotonic() - since >= 1.5 else None
        last = None
        return None

    frame = desktop._until(page, ready, "ready for one disclosure activation", seconds=20)
    status = frame.evaluate("""() => {
        const group = document.getElementById('assignment-tools');
        const before = group.open;
        group.querySelector('summary').click();
        const button = group.querySelector('button[data-action=connection]');
        return [before, group.open, !button.disabled, !!button.getClientRects().length];
    }""")
    assert status == [False, True, True, True], status
    print("opened tools once, connection check enabled", flush=True)


def _refresh_open_tools(page):
    # Check a real command-driven rerender between opening the tools and using
    # Restore. Never click a second time to paper over a collapsed disclosure.
    target = "#assignment-tools[open] button[data-action=connection]:enabled"
    button = desktop._until(page, lambda: desktop._visible(page, target), "open assignment tools", seconds=10)
    previous = button.evaluate("b => b.closest('main').dataset.nonce")
    assert previous
    desktop._action(page, target)

    def still_open():
        from playwright.sync_api import Error
        for frame in page.frames:
            try:
                result = frame.evaluate("""old => {
                    const current = document.querySelector('main[data-nonce]');
                    if (!current || current.dataset.nonce === old) return null;
                    const action = current.querySelector('#assignment-tools button[data-action=checkpointRestore]');
                    if (!action || action.disabled) return null;
                    return !!action.getClientRects().length && !current.querySelector('#classroom-tools').open;
                }""", previous)
            except Error as error:
                if frame.is_detached() or "Execution context was destroyed" in str(error):
                    continue
                raise
            if result is not None:
                assert result, "tools changed across a connection check"
                return True
        return False

    desktop._until(page, still_open, "tools after connection check", seconds=20)
    print("restore stayed available after connection check", flush=True)


def _restore(page, workspace, entry, saved, *, later=False, polling=None, number=None, verify_tools=False):
    version, short_hash, content = saved
    starter = entry.read_bytes()
    prompt = page.locator(".monaco-dialog-box:visible").filter(has_text="이전 서버 작업 저장본")
    prompt.wait_for(timeout=15_000)
    assert f"v{version}" in prompt.inner_text() and "새 폴더" in prompt.inner_text()
    if later:
        prompt.get_by_role("button", name="현재 폴더 계속 사용", exact=True).click()
        _home(page)
        desktop._until(page, lambda: desktop._visible(page, "button[data-action=checkpointSave]:enabled"),
                       "claim no longer busy after dismissing recovery")
        assert list(workspace.rglob("main.py")) == [entry]
        if verify_tools:
            _open_assignment_tools(page)
            _refresh_open_tools(page)
        else:
            desktop._action(page, 'details.tools:has(button[data-action=checkpointRestore]) > summary')
        desktop._action(page, 'button[data-action=checkpointRestore]:enabled')
    else:
        prompt.get_by_role("button", name="서버 작업 저장본 복원", exact=True).click()
    choice = page.locator(".quick-input-widget .monaco-list-row:visible").filter(
        has_text=f"작업 저장 v{version} ").filter(has_text=short_hash)
    if polling:
        polling.wait(page)
        polling.scope(number, "restored")
    choice.click(timeout=12_000)

    def opened():
        entries = list(workspace.rglob("main.py"))
        other = [p for p in entries if p != entry]
        return other[0] if len(other) == 1 and other[0].read_bytes() == content else None

    restored = desktop._until(page, opened, "unsubmitted draft restored to a new folder", seconds=20)
    assert restored.resolve() == restored and restored.parent != entry.parent
    assert entry.read_bytes() == starter and starter != content
    page.locator(f'.monaco-editor[data-uri$="/{restored.parent.name}/main.py"]:visible').first.wait_for(
        timeout=12_000)
    _home(page)
    desktop._until(page, lambda: desktop._visible(page, f'aside[aria-label="작업 코드 자동 저장"] '
                                                        f'[role=status]:has-text("마지막 복원 v{version}")'),
                   "restored folder selected")
    return restored


@contextmanager
def _seat():
    path = Path(tempfile.mkdtemp(prefix="agui-", dir="/private/tmp"))
    identity = path.stat()
    try:
        yield path
    finally:
        now = path.lstat()
        if (path.resolve() == path and (now.st_dev, now.st_ino) == (identity.st_dev, identity.st_ino)
                and not any(path.iterdir())):
            path.rmdir()


def exercise_progress(app, args, bundle):
    """Use the installed packages in a fresh interpreter and an independent class."""
    from scripts.maintenance.qa_run import verified_cases

    site, = (app.root / ".venv/lib").glob("python*/site-packages")
    folder = app.stage.parent / "progress"
    xml = app.stage / "queue.xml"
    test = ROOT / "tests/isolated/test_mac_progress.py"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "PYTHON"))}
    env.update(PYTHONPATH=os.pathsep.join(map(str, (site, ROOT))), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
               NEXT_TELEMETRY_DISABLED="1", AUTOGRADE_MAC_PROGRESS=str(folder))
    subprocess.run([
        sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-s", "-q", "--tb=short",
        "--basetemp", app.stage / "queue-temp", "--junitxml", xml, test, "--mac-ide-gui",
        "--mac-ide-app", bundle, "--classroom-long-wait", "--classroom-workers", "2",
        "--classroom-nginx", "native", "--classroom-http-server", "uvicorn-asgi",
        "--isolated-grading-image", args.image, "--classroom-next", app.root / "source/web",
    ], cwd=ROOT, env=env, check=True, timeout=370)
    assert verified_cases(xml, [test]) == 1
    app.log["grading_progress"] = json.loads((folder / "observed.json").read_bytes())
    print("verified pending receipt in packaged IDE", flush=True)


def exercise_seat(app, args, *, verified_bundle=None, turnover=None):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    version = args.mac_extension or json.loads((ROOT / "extensions/vscode/package.json").read_bytes())["version"]
    assert tuple(map(int, version.split("."))) >= (0, 5, 40)
    assert not args.mac_polling or version in ("0.5.41", "0.5.42")
    polling = Polling(args.mac_polling or "legacy") if version in ("0.5.41", "0.5.42") else None
    unpack = runpy.run_path(str(ROOT / "scripts/ide/check-python-mac-trial.py"))["unpack"]
    # Use the ZIP bytes, not a different installed copy with a matching version.
    bundle = verified_bundle if verified_bundle is not None else unpack(
        args.mac_ide, args.mac_sha256, app.stage, version)
    signature = subprocess.run(["/usr/bin/codesign", "-d", "--verbose=4", bundle],
                               capture_output=True, timeout=20, check=True).stderr.decode()
    cdhash, = re.findall(r"^CandidateCDHashFull sha256=([a-f0-9]{64})$", signature, re.MULTILINE)
    print("verified unpacked Mac IDE", version, flush=True)
    resources = bundle / "Contents/Resources"
    host = app.stage / "synthetic-host"
    host.mkdir(mode=0o700)
    (host / "previous").write_text("original host marker")
    owner, password = (secrets.token_urlsafe(26) for _ in range(2))
    app.install()
    if version == "0.5.42" and args.mac_polling == "disabled":
        exercise_progress(app, args, bundle)
    app.accounts(owner, password)
    scores = []
    history = {"990001": [], "990002": []}
    work = app.source / "src/autograde/workshops/python_bicycle"
    starter = (work / "starter/main.py").read_bytes()
    for sample in ("partial.py", "solution.py"):
        assert (work / "instructor" / sample).read_bytes() == (desktop.EXAMPLES / sample).read_bytes()
    draft = (desktop.EXAMPLES / "solution.py").read_text() + "\n# only in the working copy\n"
    previous_home = None
    receipts = set()
    ledgers = saved = None
    with _seat() as first, (_seat() if turnover else nullcontext(first)) as second, sync_playwright() as pw:
        for phase in range(2):
            if phase:
                assert ledgers is not None and saved is not None
                backup = app.backup(0, receipts=4)
                before = app.stage / "previous"
                app.root.rename(before)
                app.install()
                compare = ["--compare-data-root", before / "data"]
                result = app.invoke("rehearse-restore", *backup, *compare, ops=True)
                assert result["checks"]["checkpoint_history_compared"]
                assert result["checks"]["learning_checkpoints"] >= 2
                restored = app.invoke("restore", "--archive", *backup, *compare)
                assert restored["started"] is False
                print("replacement installed, working copies restored", flush=True)
            with app.serving(turnover.link if turnover else polling):
                admin = _assignment_admin(app.root, args.image)
                if not phase:
                    stranger, _ = _login(demo, app.web, "faculty", password)
                    base, course = _open_section(app, demo, owner, stranger)
                    teacher, _ = _login(demo, app.web, "faculty", password)
                    pins = {student: enroll_one(demo, teacher, course, student) for student in history}
                    assignment = demo["publish"](teacher, base, course, admin)
                _dashboard(admin, course, assignment, history)
                for number in ((1, 2) if phase == 0 else (3, 4)):
                    seat = second if number == 3 else first
                    workspace = seat / "current/workspace"
                    student = "990002" if number == 2 else "990001"
                    portal, _ = student_login(demo, app.web, student, pins[student])
                    if phase:
                        assert _ledgers(admin) == ledgers
                    print("opening isolated student session", number, flush=True)
                    if polling:
                        polling.scope(number, "starter")
                    close = turnover.close_window if turnover and number in (2, 3) else None
                    with workbench(pw, resources, seat, host, app.web, app.api, ca=app.stage / "ca.pem",
                                   interrupt=number == 1, close_window=close) as page:
                        def issue(seat=seat, portal=portal, course=course, student=student, assignment=assignment):
                            if turnover:
                                turnover.check_signed_out(page, seat)
                            return _issue(portal, app, course, student, assignment)

                        entry, editor = desktop._receive(page, seat, issue)
                        assert entry.is_relative_to(workspace / student) and entry.read_bytes() == starter
                        assert not (workspace / ("990002" if student == "990001" else "990001")).exists()
                        print("fresh starter", number, flush=True)
                        if phase:
                            recovered = _restore(page, workspace, entry, saved, later=number == 4,
                                                 polling=polling, number=number, verify_tools=bool(turnover) or version == "0.5.42")
                            if number == 4 and (turnover or version == "0.5.42"):
                                app.log["tools_after_refresh"] = True
                            assert recovered.read_bytes() == saved[2]
                            if turnover:
                                turnover.check_reopened(page, history[student])
                            print("verified last saved edit in a separate folder", flush=True)
                        else:
                            previous_home = check_terminal(page, seat, previous_home)
                        for score in {1: (60, 100, 60), 2: (100,), 3: (), 4: (100,)}[number]:
                            attempts = history[student]
                            best = max(attempts, key=lambda item: item[1], default=None)
                            prior = attempts[-1][0] if attempts else None
                            fields = [f"{score} / 100점"] + ([f"{best[1]} / 100점"] if best else [])
                            if turnover:
                                turnover.link.start("direct", prior)
                            if phase:
                                desktop._run_example(page, matches=True, evidence=None)
                                receipt = desktop._publish(page, fields, prior)
                            else:
                                receipt = desktop._submit(page, editor, entry,
                                    "solution.py" if score == 100 else "partial.py", fields, prior, None)
                            assert receipt not in receipts
                            if turnover:
                                turnover.check_receipt(receipt)
                            receipts.add(receipt)
                            attempts.append((receipt, score))
                            _compare(page, portal, course, student, assignment, receipt, score, best,
                                     scores, app.stage.parent)
                            _dashboard(admin, course, assignment, history)
                        if number == 1:
                            # Respect the server's ten-second change interval after an automatic save.
                            page.wait_for_timeout(10_500)
                            saved = _save_unsubmitted(page, editor, entry, draft)
                            _dashboard(admin, course, assignment, history)
                            print("unsent change acknowledged before interruption", flush=True)
                        if polling:
                            polling.wait(page, prolonged=number == 1)
                    assert not any(seat.iterdir()) and not previous_home.exists()
                    assert (host / "previous").read_text() == "original host marker"
                    if number == 2:
                        ledgers = _ledgers(admin)
                        assert len(ledgers) == 2
                    if number == 3:
                        assert _ledgers(admin) == ledgers
                        _dashboard(admin, course, assignment, history)
                    print("empty seat", number, flush=True)
    assert not first.exists() and not second.exists() and len(receipts) == len(scores) == 5
    if turnover:
        turnover.record(app.log)
    assert _pin(args.mac_ide) == args.mac_sha256
    if polling:
        assert len(polling.records) == 6 and not polling.failure
        app.log.update(classroom_polling=dict(mode=polling.mode, scopes=polling.records))
    app.log.update(mac_ide_sha256=args.mac_sha256, mac_cdhash=cdhash, extension=version, students=2,
                   clean_exits=3, interrupted_exits=1, empty_after_exit=4, starter_checks=4,
                   terminal_checks=2, saved_dirty_editor=True, replacement_restore=True, no_duplicate_save=True,
                   recovery_checks=2, deferred_restore=True, unique_receipts=len(receipts), scores=scores)
