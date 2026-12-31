"""Exercise both student UIs through the installed institution HTTPS proxy. Synthetic data only."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import sys
import traceback
from types import SimpleNamespace

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_rubric_installation import (ROOT, BundleStore, Installation, _assignment_admin, _login, _open_section,
                                       _read, check_ports, enroll_one, exclusive_rehearsal, qa_run)
from check_mac_pair import _size
from check_student_shared_seat import (SEAT, ended, hidden, login, old_page, profile, switch,
                                       test_draft, test_logout_failures)
import seat_publications as posts
from seat_browser import certificate_flag
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from scripts.build_portal_candidate import verify
from scripts.qa_files import _cli_path

PIN = "d39013b8ce3e8c3516ec9763e58627b0dd543c3d89723f9350e3c6f4cd1abbb4"
SERVER = "2dd0e0b5835f64d295705130895dbcc20a716947"
IMAGE = ("docker.io/library/autograde-kit-python-312-457e0286fc132c45"
         "@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")
STUDENTS = ("990001", "990002")


def check_material(page, student, publication):
    expect(page.locator(SEAT)).to_contain_text(posts.MATERIAL_TITLE)
    with page.expect_download() as item:
        page.locator('form[action$="/' + publication + '/download"] button').click()
    download = item.value
    assert download.path().read_bytes() == posts.pdf(student)
    download.delete()


def check_grade(page, index):
    score, label = posts.MARKS[index]
    expect(page.locator(SEAT)).to_contain_text("중간고사")
    expect(page.locator(SEAT)).to_contain_text(str(score))
    expect(page.locator(SEAT)).to_contain_text(label)
    assert posts.MARKS[1-index][1] not in page.content() and posts.PRIVATE not in page.content()
    with page.expect_response("**/privacy/dismiss") as reply:
        page.locator("[data-privacy-later]").click()
    assert reply.value.ok


def handoff(ctx, app, scenario):
    demo, course, assignment, passwords, publication = scenario
    first, second = STUDENTS
    base = app.web.public_base_url
    path = "/courses/" + course + "/"
    account = ctx.new_page()
    login(account, base, first, passwords[first])
    grade = old_page(ctx, base, path + "results")
    check_grade(grade, 0)
    materials = old_page(ctx, base, path + "materials")
    check_material(materials, first, publication)
    print("private PDF and spreadsheet verified", flush=True)
    code = old_page(ctx, base, path + "assignments")
    code.locator("label.assignment-choice input").first.check()
    code.locator(".claim-action button").click()
    receipt = code.locator("#claim-code")
    expect(receipt).to_be_visible()
    before = receipt.inner_text().strip()
    assert before
    switch(code, materials)
    hidden(code)
    switch(materials, code)
    expect(receipt).to_be_visible()
    assert before == receipt.inner_text().strip()
    api = demo["redeem"](app.api, before, assignment)
    bundles = BundleStore(app.stage / "client")
    source = app.source / "src/autograde/workshops/python_bicycle/instructor"
    ids = set()
    for filename, score in (("solution.py", 100), ("partial.py", 60)):
        sid, result = demo["submit"](api, assignment, bundles, (source / filename).read_bytes())
        assert result["score"] == score and sid not in ids
        ids.add(sid)
    print("graded both submissions", flush=True)
    results = old_page(ctx, base, path + "results")
    selector = '[data-score-assignment="' + assignment + '"] .student-score-values dd'
    assert results.locator(selector).all_text_contents()[:2] == ["60 / 100점", "100 / 100점"]
    peer = ctx.new_page()
    peer.goto(base + "/app/student")
    peer.get_by_role("button", name="로그아웃", exact=True).click()
    expect(peer.locator("[name=password]")).to_be_visible()
    for page in (account, grade, materials, code, results):
        ended(page)
        assert all(item not in page.content() for item in (first, before, posts.MARKS[0][1], *ids))
    print("next logout cleared five tabs", flush=True)
    login(peer, base, second, passwords[second])
    second_grade = old_page(ctx, base, path + "results")
    check_grade(second_grade, 1)
    assert not any(sid in second_grade.content() for sid in ids)
    expect(second_grade.locator(selector).first).to_have_text("—")
    check_material(old_page(ctx, base, path + "materials"), second, publication)
    switch(peer, results)
    ended(results)
    assert first not in results.content()
    app.log.update(submissions=2, current=60, prior_best=100, next_logout_cleared=5, distinct_pdfs=2,
                   distinct_marks=2, private_column_hidden=True, next_student_submissions=0, receipt_restored=True)


def exercise(app, faculty, owner):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    other, _ = _login(demo, app.web, "faculty", faculty)
    base, course = _open_section(app, demo, owner, other)
    teacher, _ = _login(demo, app.web, "faculty", faculty)
    pins = {s: enroll_one(demo, teacher, course, s) for s in STUDENTS}
    assignment = demo["publish"](teacher, base, course, _assignment_admin(app.root, IMAGE))
    publication = posts.publish(app, demo, teacher, base, course, assignment, STUDENTS)
    assert publication["report_enabled"]
    print("MFA, faculty grant, two activated members, assignment, materials, gradebook and report", flush=True)
    url = app.web.public_base_url

    def authenticate(page, origin):
        login(page, origin, STUDENTS[0], pins[STUDENTS[0]])

    def next_login(page):
        form = page.locator("form:has(input[name=student_key])")
        form.locator("input[name=student_key]").fill(STUDENTS[0])
        form.locator("input[name=password]").fill(pins[STUDENTS[0]])
        form.locator("button").first.click()
        page.get_by_role("button", name="나중에 선택하고 닫기").click()
        expect(page.get_by_role("button", name="로그아웃", exact=True)).to_be_visible()

    cert = certificate_flag(SimpleNamespace(ca_path=app.stage / "ca.pem"), url)
    errors, checks = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True, args=[cert]) as browser:
        for check in (handoff, test_draft, test_logout_failures):
            print(check.__name__, flush=True)
            with profile(browser, url) as ctx:
                ctx.on("weberror", lambda exc: errors.append(type(exc.error).__name__))
                if check is handoff:
                    handoff(ctx, app, (demo, course, assignment, pins, publication["material_id"]))
                else:
                    checks.extend(check(ctx, url, None, next_login if check is test_draft else authenticate))
                assert not errors
        app.log.update(chrome=browser.version, additional_checks=checks, web_errors=len(errors))


def run(args):
    verify(args.candidate, PIN)
    info = json.loads(_read(args.candidate / "portal/release.json", 8192))
    assert info["source_commit"] == SERVER and info["production_approved"] is False
    server = info["editions"][args.operator]
    args.archive = args.candidate / "portal" / server["file"]
    args.sha256, args.image = server["zip_sha256"], IMAGE
    RunnerImageAvailabilityChecker().check(normalize_runner_image(IMAGE))
    with exclusive_rehearsal(), qa_run.attempt(args.output, args.media, mac_grading=True) as (folder, log):
        app = Installation(folder, args, log)
        app.install()
        manifest = app.source / ".autograde-source-manifest.json"
        assert sha256(manifest.read_bytes()).hexdigest() == server["manifest_sha256"]
        assert log["google_available"] is (args.operator == "google") and log["wheel_sha256"] == server["wheel_sha256"]
        owner, faculty = (secrets.token_urlsafe(26) for _ in range(2))
        app.accounts(owner, faculty)
        with app.serving():
            exercise(app, faculty, owner)
        check_ports()
        verify(args.candidate, PIN)
        log.update(passed=True, synthetic=True, production_approved=False, local_https=True,
                   candidate_sha256=PIN, bytes=_size(folder))
    summary = json.loads(_read(args.output / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(folder)
    else:
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert _size(folder) == 0 and len(list(folder.rglob("*"))) == 3
    print("정리 확인 완료", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate", "media", "offline", "output"):
        parser.add_argument("--"+name, type=_cli_path, required=True)
    parser.add_argument("--operator", choices=("standard", "google"), default="standard")
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.flags.dont_write_bytecode or os.geteuid()==0 or (
            sys.platform, platform.machine()) != ("darwin","arm64"):
        parser.error("Apple Silicon 일반 계정에서 Python 3.12 -IB로 실행하세요.")
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(args.output))
            or args.output.parent.resolve(strict=True) != args.output.parent
            or args.output.parent.stat().st_uid != os.geteuid() or args.output.parent.stat().st_mode & 0o077
            or os.path.lexists(args.output) or args.output.is_relative_to(args.offline.resolve())):
        parser.error("전용 시험 폴더를 준비하세요.")
    os.umask(0o077)
    try:
        run(args)
    except BaseException as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
