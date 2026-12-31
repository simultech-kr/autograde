"""Verify the installed VSIX against an empty, private, loopback HTTPS class on macOS."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import traceback
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src"), str(ROOT / "scripts")]

from playwright.sync_api import expect, sync_playwright
import pytest

import check_graded_lesson as checks
import classroom_https as tls
from graded_interruption import fail_one_execution
from graded_lesson import first, STUDENTS, enroll_pair, get_score, issue
from check_vscode_progress import editor, resume
from check_teacher_delivery import _home, _visible_score
from verify_vscode_python import APP, receive, webview
from vscode_progress_profile import Profile
import test_python_mac_desktop as desktop
from scripts.ide.build_vscode_candidate import RECOVERY, RELEASES, preview
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read

PIN = "bc8ea4dd7a85dc590e404399ea17475e7d021c1ff25da6d7a597d0bc3f2e4684"
VERSION = RECOVERY.version
FILE = f"Autograde-VSCode-{VERSION}-{PIN[:8]}/{RECOVERY.filename}"
PARTIAL = "x, y = map(int, input().split())\nprint(abs(x + y))\n"
SOLUTION = "x, y = map(int, input().split())\nprint(x + y)\n"


@contextmanager
def count_uploads():
    """Only log HTTP status codes for IDE submission POSTs in this private Nginx."""
    render = tls._deploy

    def instrument(folder, *args, **kwargs):
        assert folder.parent == ROOT / "build" and folder.name.startswith("tls-class-")
        value = render(folder, *args, **kwargs)
        config = folder / "config/nginx.conf"
        content = config.read_text()
        header = "http {\n"
        upload = "*/(?:submissions|learning-checkpoints)$ {"
        assert content.count(header) == content.count(upload) == 1
        head, section = content.split(upload)
        block, rest = section.split("\n    }", 1)
        assert block.count("access_log off;") == 1
        head = head.replace(header, header + """
    log_format qa_status '$status';
    map "$request_method:$uri" $qa_ide_submit {
        default 0;
        POST:/v1/assignments/AutogradeReadiness/submissions 0;
        ~^POST:/v1/assignments/[^/]+/submissions$ 1;
    }
""")
        block = block.replace("access_log off;", "access_log logs/qa-posts qa_status if=$qa_ide_submit;")
        config.write_text(head + upload + block + "\n    }" + rest)
        return value

    with patch.object(tls, "_deploy", instrument):
        yield


def stage(message):
    print("PASS", message, flush=True)


def _save(page, entry, answer):
    desktop._edit(page, editor(page, entry), answer)
    page.keyboard.press("Meta+s")
    desktop._until(page, lambda: entry.read_text() == answer, "save IDE source", seconds=15)
    _home(page)


def _action(page, action):
    selector = f"button[data-action={action}]:visible:enabled"
    home = webview(page, "section.next")
    if not home.locator(selector).count() and not home.locator("#assignment-tools[open]").count():
        desktop._action(page, "#assignment-tools > summary:visible")
    desktop._action(page, selector)


def _interruption(page, sid, *, same):
    frame = webview(page, ".result", "채점 중단")
    expect(frame.locator(".result code")).to_have_text(sid)
    expect(frame.locator("section.next")).to_contain_text("교수자에게 접수번호")
    _action(page, "submit")
    modal = page.locator(".monaco-dialog-box:visible")
    inspect = modal.get_by_role("button", name="기존 접수 확인", exact=True)
    expect(inspect).to_be_visible()
    expect(modal).to_contain_text(sid)
    expect(modal).to_contain_text("채점 중단")
    expect(modal.get_by_role("button", name="같은 답안 새로 제출" if same else "현재 답안 새로 제출",
                             exact=True)).to_be_visible()
    if not same:
        expect(modal).to_contain_text("같은지 확인할 수 없습니다")
        expect(modal).not_to_contain_text("같은 답안이 이미 접수")
    inspect.click()
    expect(modal).to_have_count(0)
    # The sidebar can still show the interrupted receipt even if opening the result tab failed.
    context = "기존 접수 확인 · 추가 제출 없음 · 접수번호 " + sid
    detail = webview(page, "body > p.hint", context)
    expect(detail.locator("body > p.hint").first).to_have_text(context)
    expect(detail.locator("body > p.hint").nth(1)).to_contain_text("채점 중단")


def _web_submit(student, invite, task, arm):
    assert student.goto(invite).ok
    get = student.locator(f'article[data-assignment="{task}"]').get_by_test_id
    get("practice-open").click()
    get("practice-editor-code").fill(SOLUTION)
    get("practice-editor-run").click()
    expect(get("practice-editor-results")).to_have_text("1 / 1 통과", timeout=30_000)
    get("practice-editor-use").click()
    expect(get("web-submission-preview")).to_have_text(SOLUTION)
    get("web-submission-confirm").check()
    arm.mkdir(mode=0o700)
    with student.expect_response("**/assignments/" + task + "/submissions") as response:
        get("web-submission-send").click()
    assert response.value.status == 202
    ack = response.value.json()["result"]
    assert not ack["replayed"]
    banner = student.get_by_test_id("web-submission-receipt")
    expect(banner).to_have_attribute("data-submission-id", ack["submission_id"])
    expect(banner).to_contain_text("채점 중단 · 접수 유지", timeout=45_000)
    return ack["submission_id"]


def _regrade(teacher, base, sid):
    assert teacher.goto(base + "/submissions/" + sid).ok
    form = teacher.locator('form[action$="/' + sid + '/retry"]')
    box = form.locator("input[name=confirm]")
    expect(box).not_to_be_checked()
    box.check()
    with teacher.expect_response("**/" + sid + "/retry") as response:
        form.get_by_role("button", name="이 접수로 채점 복구").click()
    assert response.value.status in (302, 303)


def exercise(session, pw, browser, directory, arm, profile):
    def page():
        context = browser.new_context(base_url=session.origin, locale="ko-KR", service_workers="block")
        context.set_default_timeout(15_000)
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(session.origin + "/")
                      else route.abort())
        return context.new_page()

    admin, teacher, student, peer = (page() for _ in range(4))
    base, codes = first.create_class(admin, session)
    key = base.split("/")[2]
    first.permission_setup(admin, session, base, codes, teacher, directory)
    invite = enroll_pair(teacher, [student, peer], base, directory)
    assignment = first.publish(teacher, base, directory, readiness=True)
    assert student.goto(invite).ok
    student.get_by_role("button", name="나중에 선택", exact=True).click()
    stage("private Python assignment and two student accounts")

    def claim():
        return issue(student, key, assignment, session.api_origin)

    def count():
        rows = {r.student_key: r for r in session.state.list_bundle_dashboard_rows(course_key=key, assignment_id=assignment)}
        assert set(rows) == set(STUDENTS) and rows[STUDENTS[1]].submission_count == 0
        return rows[STUDENTS[0]].submission_count

    def posts():
        lines = (session.paths.root.parent / "logs/qa-posts").read_text().splitlines()
        assert all(line == "202" for line in lines)
        return len(lines)

    def latest():
        return get_score(student, key, assignment)

    def interrupted(version):
        before = latest()
        assert before["grading_interrupted"] and before["score"] is None and before["version"] == version
        sid = before["submission_id"]
        failure = session.state.get_bundle_submission(sid)
        assert failure.failure_code == "sandbox_execution_failed" and not arm.exists()
        assert count() == version and posts() == 1
        return sid, session.state.get_bundle_receipt(sid)

    def verify_recovery(ide, sid, receipt, version, marks):
        assert count() == version and posts() == 1
        _regrade(teacher, base, sid)
        desktop._until(ide, lambda: session.state.get_bundle_submission(sid).state.value == "published",
                       "publication", seconds=50)
        _home(ide)
        _action(ide, "result")
        _visible_score(ide, sid, marks)
        current = latest()
        assert current["version"] == version and current["score"] == marks[0]
        assert current["previous_best_score"] == (marks[1] if version == 2 else None)
        assert current["submission_id"] == sid and session.state.get_bundle_receipt(sid) == receipt
        assert count() == version and posts() == 1

    with profile.open(pw) as ide:
        entry = receive(ide, profile.workspace, SimpleNamespace(count=count, claim=claim))
        assert posts() == 0
        stage("fresh claim and download without submission")
        _save(ide, entry, PARTIAL)
        _action(ide, "submit")
        modal = ide.locator(".monaco-dialog-box:visible")
        arm.mkdir(mode=0o700)
        modal.get_by_role("button", name="본인 작업물 확인 후 제출", exact=True).click()
        webview(ide, ".result", "채점 중단", timeout=45)
        first_id, first_record = interrupted(1)
        _interruption(ide, first_id, same=True)
        stage("confirmed IDE interruption, identical file opens receipt")
        verify_recovery(ide, first_id, first_record, 1, [60])
        stage("original IDE receipt recovered at 60")
        _save(ide, entry, SOLUTION)

    assert _read(entry, 1 << 20) == SOLUTION.encode()
    web_id = _web_submit(student, invite, assignment, arm)
    sid, record = interrupted(2)
    assert sid == web_id and sid != first_id
    assert latest()["previous_best_score"] == 60
    stage("web submission interrupted with previous best still available")
    with profile.open(pw) as ide:
        resume(ide, claim)
        assert _read(entry, 1 << 20) == SOLUTION.encode()
        _home(ide)
        _interruption(ide, sid, same=False)
        stage("new IDE session, web receipt inspected, no implicit submission")
        verify_recovery(ide, sid, record, 2, [100, 60])
        stage("web receipt recovered at 100 with previous best 60 in installed IDE")
        _save(ide, entry, PARTIAL)
        _action(ide, "submit")
        ide.locator(".monaco-dialog-box:visible").get_by_role(
            "button", name="본인 작업물 확인 후 제출", exact=True).click()
        desktop._until(ide, lambda: count() == 3, "explicit third answer")
        third = latest()
        assert third["submission_id"] not in (sid, first_id) and third["version"] == 3
        _visible_score(ide, third["submission_id"], [60, 100])
        assert posts() == 2 and count() == 3 and latest()["previous_best_id"] == web_id
        assert get_score(peer, key, assignment) is None
        stage("intentional resubmission at 60, previous best 100")
    assert _read(entry, 1 << 20) == PARTIAL.encode()
    return entry


def tools():
    files = checks.helpers(with_interruption=True)
    for name in ("check_installed_interruption", "verify_vscode_python", "vscode_progress_profile",
                 "check_teacher_delivery", "check_vscode_progress", "test_python_mac_desktop"):
        path = HERE / f"{name}.py"
        files[str(path.relative_to(ROOT))] = sha256(_read(path, 2 << 20)).hexdigest()
    return sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def verify(web, lab, vsix):
    with TemporaryDirectory(dir="/private/tmp", prefix="ag-ide-") as tmp, count_uploads(), \
            fail_one_execution(Path(tmp)) as arm, first.first_course_server(web, first.IMAGE, lab=lab) as session, \
            sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True, headless=True,
            args=[first.certificate_flag(session.proxy), "--no-proxy-server"]) as browser:
        directory = Path(tmp)
        (directory / "ca.pem").write_bytes(_read(session.proxy.ca_path, 4096))
        profile = Profile(directory, vsix, session.api_origin, session.origin, version=VERSION, pin=PIN)
        editor_version, files = profile.install()
        assert files == 245
        stage("installed and compared all 245 VSIX runtime files")
        try:
            entry = exercise(session, pw, browser, directory, arm, profile)
        except pytest.fail.Exception as error:
            raise AssertionError("temporary editor timeout") from error
        profile.uninstall()
        assert _read(entry, 1 << 20) == PARTIAL.encode()
        stage("uninstalled and preserved the synthetic student's personal file")
    assert not directory.exists() and not session.paths.root.parent.exists()
    return dict(editor=editor_version, extension=VERSION, vsix_sha256=PIN, runtime_files=files, chrome=browser.version,
                temporary_profile_removed=True, uninstalled=True, personal_file_preserved=True, logins=2,
                same_archive_checks=1, web_receipt_checks=1, receipt_tabs_checked=2, official=3, ide_posts=2, recovery_requests=2,
                current=[60, 100, 60], previous_best=[None, 60, 100], peer_submissions=0)


def run(options):
    from autograde.python_lab_browser import read_template, PACKAGE_SHA256
    output = options.output
    vsix = options.media / FILE
    assert output.parent == ROOT / "build" or output.parent.parent == ROOT / "build"
    assert output.resolve() == output and output.parent.is_dir() and not options.media.is_relative_to(output)
    assert not options.lab.is_relative_to(output) and sha256(_read(vsix, 8 << 20)).hexdigest() == PIN
    read_template(options.lab, packaged=True)
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", APP.parent], check=True, timeout=90)
    src = ROOT / "extensions/vscode"
    before = preview._digest(preview._index(src, ("src",)))
    assert RELEASES[before] == RECOVERY
    inputs, files = checks.portal_source_bundle.inspect(ROOT)
    fingerprint = tools()
    key = sha256(("installed-interruption-v2-" + PIN).encode()).hexdigest()
    with stable_run.attempt(output, ROOT / "web", retry_key=key) as (work, record):
        if work is None:
            return
        checks.layout.prepare(work, files, {})
        web = work / "web"
        for command in (["node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
                        ["node_modules/next/dist/bin/next", "build", "--webpack"]):
            subprocess.run(["node", *command], cwd=web, timeout=420, check=True,
                           env=dict(os.environ, CI="1", NEXT_TELEMETRY_DISABLED="1"))
        data = verify(web, options.lab, vsix)
        assert fingerprint == tools() and inputs == checks.portal_source_bundle.inspect(ROOT)[0]
        assert before == preview._digest(preview._index(src, ("src",)))
        assert sha256(_read(vsix, 8 << 20)).hexdigest() == PIN
        record.update(data, synthetic=True, passed=True, production_approved=False, inputs_sha256=inputs["inputs_sha256"],
                      typescript_sha256=before, tools_sha256=fingerprint, lab_sha256=PACKAGE_SHA256,
                      scratch_bytes=sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "output", "lab"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and (sys.platform, platform.machine()) == ("darwin", "arm64") and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -IB as a regular user on an Apple Silicon test Mac")
    os.umask(0o077)
    try:
        run(args)
    except Exception as exc:
        for frame in traceback.extract_tb(exc.__traceback__):
            if Path(frame.filename).is_relative_to(ROOT):
                print("FAILED", Path(frame.filename).name, frame.lineno, type(exc).__name__, flush=True)
        sys.exit(1)
