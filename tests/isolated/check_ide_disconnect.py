"""Disconnect a lost lab seat from the built student portal. Synthetic loopback only."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import traceback
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src"), str(ROOT / "scripts")]

from playwright.sync_api import expect, sync_playwright
import check_graded_lesson as checks
from graded_lesson import first, device, STUDENTS, enroll_pair, issue, get_score, BundleStore
from institution_guard import exclusive_rehearsal
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read

AUTH = "/v1/device-authorizations"
MANAGE = "IDE 연결 관리"
DISCONNECT = "이 수업의 IDE 연결 해제"


def stage(message):
    print("PASS", message, flush=True)


def approve(api, code):
    client = device.Browser(api)
    challenge = client.request(AUTH, payload=dict(device_name="Lab", claim_code=code), expected=(201,))
    payload = dict(device_code=challenge["device_code"])
    client.request("/v1/assignment-claims/redeem", payload=dict(**payload, claim_code=code))
    return payload


def connect(api, code):
    client = device.Browser(api)
    token = client.request(AUTH + "/token", payload=approve(api, code))
    client.authorization = "Bearer " + token["access_token"]
    return client, dict(refresh_token=token["refresh_token"])


def blocked(status, call):
    try:
        call()
    except device.DemoHTTPError as error:
        assert error.status == status
        return
    raise AssertionError("old seat retained access")


def button(parent, label):
    return parent.get_by_role("button", name=label, exact=True)


def exercise(session, browser, tmp):
    errors = []

    def page():
        context = browser.new_context(base_url=session.origin, locale="ko-KR", service_workers="block")
        context.set_default_timeout(15_000)
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(session.origin + "/")
                      else route.abort())
        tab = context.new_page()
        tab.on("pageerror", lambda error: errors.append(type(error).__name__))
        return tab

    admin, teacher, student, peer = (page() for _ in range(4))
    base, codes = first.create_class(admin, session)
    key = base.split("/")[2]
    first.permission_setup(admin, session, base, codes, teacher, tmp)
    invite, password = enroll_pair(teacher, [student, peer], base, tmp, relogin=True)
    task = first.publish(teacher, base, tmp, readiness=True)
    assert student.goto(invite).ok
    button(student, "나중에 선택").click()
    api = SimpleNamespace(public_base_url=session.api_origin, demo_tls_context=session.tls_context)
    endpoint = "/student/api/course/" + key + "/ide-connection"
    posts = []
    student.on("request", lambda r: posts.append(r.method) if r.url == session.origin + endpoint else None)

    def fresh():
        return issue(student, key, task, session.api_origin)

    def login():
        return connect(api, fresh())

    trigger = button(student, MANAGE)
    modal = student.get_by_role("dialog", name=MANAGE, exact=True)
    confirm = button(modal, DISCONNECT)

    def review():
        trigger.click()
        expect(modal).to_contain_text("02분반")
        expect(modal.locator("dd").first).to_have_text("1개")
        expect(confirm).to_be_enabled()

    expect(trigger).to_be_visible()
    assert not posts
    a, _ = login()
    b, _ = connect(api, issue(peer, key, task, session.api_origin))
    source = b"x, y = map(int, input().split())\nprint(x + y)\n"
    bundle = device._submission_bundle(BundleStore(tmp / "answers"), source)
    route = f"/v1/assignments/{task}/submissions"
    data = bundle.path.read_bytes()
    receipt = a.request(route, archive=data, expected=(202,), idempotency_key=secrets.token_hex(16))
    sid = receipt["submission"]["submission_id"]
    result = f"/v1/submissions/{sid}/result"
    student.wait_for_function("() => document.visibilityState === 'visible'")
    for _ in range(120):
        if session.state.get_bundle_submission(sid).state.value == "published":
            break
        student.wait_for_timeout(500)
    assert a.request(result)["result"]["score"] == 100
    stage("two IDE logins and one graded answer")

    review()
    student.keyboard.press("Escape")
    expect(modal).to_have_count(0)
    expect(trigger).to_be_focused()
    assert a.request(result)["result"]["score"] == 100
    review()
    new, refresh = login()
    with student.expect_response("**" + endpoint) as changed:
        confirm.click()
    assert changed.value.status == 409
    expect(modal.get_by_role("alert")).to_contain_text("해제하지 않았습니다")
    expect(confirm).to_have_count(0)
    assert new.request(result)["result"]["score"] == 100
    blocked(401, lambda: a.request(result))
    button(modal, "상태 다시 확인").click()
    expect(confirm).to_be_visible()
    button(modal, "취소").click()
    stage("cancel, focus return and stale confirmation after replacement")

    waiting = approve(api, fresh())
    # Leave the next code visible in the same browser until the confirmed revoke.
    with student.expect_response("**/claims") as issued:
        student.get_by_role("button", name=re.compile(r"(수령 코드|이 실습 연결 코드) 발급$")).click()
    unused = issued.value.json()["result"]["claim"]["code"]
    panel = student.get_by_role("region", name="과제 수령 코드", exact=True)
    expect(panel).to_be_visible()
    review()
    expect(modal.locator("dd")).to_have_text(["1개", "1개", "1개"])
    for width, theme in ((320, "light"), (390, "dark"), (1280, "light")):
        student.set_viewport_size({"width": width, "height": 780})
        student.emulate_media(color_scheme=theme)
        assert modal.evaluate("""d => d.scrollWidth <= d.clientWidth + 1 &&
            document.documentElement.scrollWidth <= window.innerWidth + 1 &&
            [...d.querySelectorAll('button')].every(b => b.offsetHeight >= 44 && b.scrollWidth <= b.clientWidth + 1)""")
    preview = modal.screenshot(animations="disabled")
    confirm.click()
    expect(modal).to_contain_text("이 수업의 IDE 연결을 해제했습니다.")
    expect(confirm).to_have_count(0)
    button(modal, "닫기").click()
    expect(panel).to_have_count(0)
    stage("mobile and desktop dialog, active login, approved seat and unused code removed")

    blocked(401, lambda: new.request(result))
    blocked(401, lambda: new.request(route, archive=data, expected=(202,)))
    blocked(401, lambda: device.Browser(api).request("/v1/tokens/refresh", payload=refresh))
    blocked(400, lambda: device.Browser(api).request(AUTH + "/token", payload=waiting))
    blocked(403, lambda: approve(api, unused))
    trigger.click()
    expect(modal).to_contain_text("해제할 IDE 연결이나 수령 코드가 없습니다.")
    expect(confirm).to_have_count(0)
    button(modal, "닫기").click()
    assert posts == ["POST"] * 7
    assert b.request("/v1/accepted-assignments")["assignments"][0]["assignment_id"] == task
    assert get_score(peer, key, task) is None
    latest = get_score(student, key, task)
    assert latest["submission_id"] == sid and latest["score"] == 100
    restored, _ = login()
    assert restored.request(result)["result"]["score"] == 100
    # A replacement web login must stop the abandoned browser but keep the IDE
    # alive until the student explicitly disconnects the course from the new seat.
    student.clock.install()
    assert student.goto(invite).ok
    expect(trigger).to_be_visible()
    remaining = fresh()
    trusted = page()
    assert trusted.goto(invite).ok
    form = trusted.locator("form:has(input[name=student_key])")
    form.locator("[name=student_key]").fill(STUDENTS[0])
    form.locator("[name=password]").fill(password)
    form.locator("button").first.click()
    expect(button(trusted, MANAGE)).to_be_visible()
    later = button(trusted, "나중에 선택하고 닫기")
    if later.is_visible():
        later.click()
    assert student.evaluate("!document.hidden && document.hasFocus()")
    student.clock.fast_forward(20_100)
    expect(student.get_by_test_id("student-seat-ended")).to_be_visible()
    assert STUDENTS[0] not in student.locator("body").text_content()
    assert restored.request(result)["result"]["score"] == 100
    button(trusted, MANAGE).click()
    replacement = trusted.get_by_role("dialog", name=MANAGE, exact=True)
    expect(replacement.locator("dd")).to_have_text(["1개", "0개", "1개"])
    button(replacement, DISCONNECT).click()
    expect(replacement).to_contain_text("이 수업의 IDE 연결을 해제했습니다.")
    blocked(401, lambda: restored.request(result))
    blocked(403, lambda: approve(api, remaining))
    assert b.request("/v1/accepted-assignments")["assignments"][0]["assignment_id"] == task
    stage("new browser signs in, abandoned screen cleared, explicit IDE and code cancellation")
    rows = {r.student_key: r for r in session.state.list_bundle_dashboard_rows(course_key=key, assignment_id=task)}
    assert [rows[s].submission_count for s in STUDENTS] == [1, 0] and not errors
    stage("read, submit, refresh, delayed login and reuse denied; peer and grade intact; fresh login")
    return dict(students=2, posts=len(posts), widths=[320, 390, 1280], cancelled=True, stale_blocked=True,
                old_seat_denials=5, turnover=True, replacement_denials=2, peer_still_connected=True, new_login=True, submissions=[1, 0],
                grade=100, browser=browser.version, preview_sha256=sha256(preview).hexdigest()), preview


def verify(web, lab):
    with TemporaryDirectory(prefix="ag-disconnect-") as private, first.first_course_server(web, first.IMAGE, lab=lab) as session, \
            sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True,
            args=[first.certificate_flag(session.proxy), "--no-proxy-server"]) as browser:
        result = exercise(session, browser, Path(private))
    assert not os.path.lexists(private) and not os.path.lexists(session.paths.root.parent)
    return result


def fingerprint():
    files = checks.helpers()
    for name in (Path(__file__).name, "institution_guard.py"):
        files[name] = sha256(_read(HERE / name, 2 << 20)).hexdigest()
    return sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def run(options):
    from autograde.python_lab_browser import read_template, PACKAGE_SHA256
    read_template(options.lab, packaged=True)
    start, files = checks.portal_source_bundle.inspect(ROOT)
    tools = fingerprint()
    key = sha256(("student-ide-disconnect-v1:" + PACKAGE_SHA256).encode()).hexdigest()
    with exclusive_rehearsal(), stable_run.attempt(options.output, ROOT / "web", retry_key=key) as (work, record):
        if work is None:
            return
        checks.layout.prepare(work, files, {})
        web = work / "web"
        for command in (["node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
                        ["node_modules/next/dist/bin/next", "build", "--webpack"]):
            subprocess.run(["node", *command], cwd=web, timeout=420, check=True,
                           env=dict(os.environ, CI="1", NEXT_TELEMETRY_DISABLED="1"))
        result, preview = verify(web, options.lab)
        assert tools == fingerprint() and start == checks.portal_source_bundle.inspect(ROOT)[0]
        record.update(result, synthetic=True, passed=True, production_approved=False,
                      inputs_sha256=start["inputs_sha256"], tools_sha256=tools, lab_sha256=PACKAGE_SHA256,
                      scratch_bytes=sum(f.stat().st_size for f in work.rglob("*") if not f.is_symlink() and f.is_file()))
    if options.preview:
        with options.preview.open("xb") as out:
            out.write(preview)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lab", required=True, type=_cli_path)
    parser.add_argument("--output", required=True, type=_cli_path)
    parser.add_argument("--preview", type=_cli_path)
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        parser.error("Python 3.12 -IB")
    os.umask(0o077)
    options = parser.parse_args()
    try:
        run(options)
    except BaseException as error:
        for frame in traceback.extract_tb(error.__traceback__):
            if Path(frame.filename).is_relative_to(ROOT):
                print("FAILED", Path(frame.filename).name, frame.lineno, type(error).__name__, flush=True)
        sys.exit(1)
