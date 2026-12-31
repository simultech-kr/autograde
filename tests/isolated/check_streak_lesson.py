"""Real single-lesson ZIP handoff on an offline institutional wheel and a temporary HTTPS class.

Run in isolated Python 3.12 with Chrome, nginx, Node, uv, local Docker and the
pinned offline runtime available. Only a synthetic teacher and students are used.
"""
from argparse import ArgumentParser
from base64 import b64decode
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PIN = "1812a7819b142c1ad8f80d7f9b167c19b489d80d252976b8bce2a913f07196c6"
STARTER = "9ba95f39249716bb8efa3225dacf9e6633fb50ed079e6ac8da6754c32ecbdd24"


def shot(locator, dest, name):
    expect(locator).to_be_visible()
    locator.page.mouse.move(0, 0)
    locator.screenshot(path=dest / f"{name}.png", animations="disabled")


def teach(page, base, session, raw, doc, starter, answers, output):
    from check_mac_score_workshop import check_downloads, inspect_public

    course, admin = session[2], session[5]
    assert not admin.list_drafts(course) and admin.grading_runtime == "docker"
    assert page.goto(base + "/assignments/new").ok
    page.get_by_role("link", name="이전 과제 가져오기", exact=True).first.click()
    assert urlsplit(page.url).path == urlsplit(base).path + "/assignments/import"
    form = page.locator('form[action$="/assignments/import"]')
    form.locator("[name=file]").set_input_files(dict(name="instructor.zip", mimeType="application/zip", buffer=raw))
    form.get_by_role("button", name="저장 전 확인").click()
    expect(form.locator("[name=review_sha256]")).to_have_value(PIN)
    expect(form.locator("[data-import-summary]")).to_contain_text(doc["title"])
    assert not admin.list_drafts(course)
    form.locator("[name=no_deadline]").check()
    shot(form.locator("[data-import-summary]"), output, "import-summary")
    shot(form, output, "import")
    form.get_by_role("button", name="비공개 초안으로 가져오기").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    item, = admin.list_drafts(course)
    draft_id = item["draft_id"]
    draft = admin.get_draft(course, draft_id)
    assert draft["visibility"] == "draft" and not draft["can_publish"] and not draft["latest_check"]
    assert not draft["due_at"] and draft["result_policy"] == "immediate"
    for field in ("title", "description", "tests", "result_policy", "negative_score"):
        assert draft[field] == doc[field]
    assert admin.python_sources(course, draft_id, draft["revision"], "grading") == answers
    trust = page.locator("[name=trusted_code]")
    expect(trust).not_to_be_checked()
    trust.check()
    shot(page.locator("#draft-validation"), output, "draft")
    page.get_by_role("button", name="현재 저장 버전 검증 시작", exact=True).click()
    link = page.locator("[data-student-preview-link]")
    expect(link).to_be_visible(timeout=120_000)
    validated = admin.get_draft(course, draft_id)
    assert validated["can_publish"] and not validated["published_assignment_id"]
    assert [(case["case"], case["score"], case["passed"]) for case in
            validated["latest_check"]["details"]["cases"]] == [("solution", 100, True), ("negative", 60, True)]
    validation = page.locator("#draft-validation table").filter(has_text="검증 항목")
    shot(validation, output, "validated")
    with page.context.expect_page() as opened:
        link.click()
    preview = opened.value
    expect(preview.locator("[data-browser-readiness]")).to_contain_text("3/3")
    assert preview.locator("[data-preview-source]").text_content() == starter["main.py"]
    assert preview.locator("[data-preview-readme]").text_content() == starter["README.md"]
    inspect_public(preview.locator("body").text_content(), answers, doc)
    shot(preview.locator("[data-preview-result]"), output, "preview-feedback")
    preview.close()
    publish = page.locator('form[action$="/publish"]')
    for field in ("[name=delivery][value=browser]", "[name=confirm_practice]", "[name=confirm_web]", "[name=confirm]"):
        publish.locator(field).check()
    shot(publish, output, "publish")
    publish.get_by_role("button", name="과제와 브라우저 실습 함께 공개").click()
    expect(page.locator("#browser-setup")).to_contain_text("2/2")
    shot(page.locator("#browser-setup"), output, "published")
    assignment = admin.get_draft(course, draft_id)["published_assignment_id"]
    assert assignment == urlsplit(page.url).path.split("/")[-1]
    with TemporaryDirectory() as scratch:
        check_downloads(page, Path(scratch), doc, starter, answers)
        practice = sha256((Path(scratch) / "practice.zip").read_bytes()).hexdigest()
    print("Teacher ZIP, review, validation, publication and downloads passed", flush=True)
    return assignment, practice


def offline_exports(browser, handout, answers, folder):
    """Take both submissions from separate, real main.py downloads."""
    from scripts.streak_class import build
    source = handout / "student" / build.STUDENT
    with browser.new_context(offline=True, service_workers="block") as ctx:
        page = ctx.new_page()
        page.goto(source.as_uri())
        page.locator("#practice").click()
        exports = {}
        for role, passed in (("negative", 2), ("solution", 3)):
            code = answers[role]
            page.locator("#source").fill(code)
            page.locator("#run").click()
            expect(page.locator("#count")).to_have_text(f"{passed} / 3 통과", timeout=45_000)
            page.locator("#export").click()
            with page.expect_download() as save:
                page.get_by_role("button", name="파일 저장", exact=True).click()
            download = save.value
            assert download.suggested_filename == "main.py"
            dest = folder / role / "main.py"
            dest.parent.mkdir()
            download.save_as(dest)
            assert dest.read_bytes() == code.encode()
            download.delete()
            exports[role] = dest
        return exports


def learn(page, session, assignment, doc, starter, answers, output, exports=None):
    from section_student_journey import _confirm_submission

    origin = session[0].public_base_url
    sid = "990001"
    assert page.goto(origin + "/app/student").ok
    login = page.locator('form:has(input[name="student_key"])')
    login.locator("[name=student_key]").fill(sid)
    login.locator("[name=password]").fill(session[4][sid])
    with page.expect_response(origin + "/student/api/login") as logged:
        login.get_by_role("button", name="로그인", exact=True).click()
    assert logged.value.ok
    course = session[2]
    scope = origin + f"/student/api/course/{course}/assignments/{assignment}"
    close = page.get_by_role("button", name="나중에 선택하고 닫기")
    page.add_locator_handler(close, lambda: close.click())
    assert page.goto(origin + f"/app/student?course_key={course}&assignment={assignment}").ok
    expect(page.locator(f'article[data-assignment="{assignment}"]')).to_be_visible(timeout=20_000)
    article = page.locator(f'article[data-score-assignment="{assignment}"]')
    get = page.get_by_test_id
    attempts, submissions = [], []
    page.on("request", lambda r: attempts.append(r.url) if r.method == "POST" and r.url.endswith("/submissions") else None)
    for version, (role, passed, score, previous) in enumerate(
            [("negative", 2, 60, "—"), ("solution", 3, 100, "60 / 100점")], 1):
        if exports:
            get("web-submission-open").click()
            get("web-submission-file").set_input_files(exports[role])
        else:
            with page.expect_response(scope + "/practice.zip") as package:
                get("practice-open").click()
            assert package.value.ok
            code = get("practice-editor-code")
            expect(code).to_have_value(starter["main.py"] if version == 1 else answers["negative"])
            code.fill(answers[role])
            get("practice-editor-run").click()
            expect(get("practice-editor-results")).to_have_text(f"{passed} / 3 통과", timeout=30_000)
            expect(get("practice-editor-case")).to_have_count(3)
            if version == 1:
                shot(get("practice-editor"), output, "practice")
            get("practice-editor-use").click()
        assert len(attempts) == version - 1
        receipt = _confirm_submission(page, article, scope + "/submissions", answers[role], score, previous)
        assert receipt not in submissions and attempts == [scope + "/submissions"] * version
        submissions.append(receipt)
        expect(article).to_contain_text(f"버전 {version}")
        if version == 1:
            expect(article.get_by_test_id("first-correction")).to_contain_text(doc["tests"][2]["hint"])
            shot(article, output, "score-60")
            article.get_by_role("button", name=re.compile("^평가 항목")).first.click()
            failed = article.locator("details[data-status][open]")
            expect(failed).to_have_count(2)
            expect(failed.nth(1)).to_contain_text(doc["tests"][4]["hint"])
            expect(failed.nth(1)).not_to_contain_text("입력:")
            expect(failed.nth(1)).not_to_contain_text("예상 출력:")
            shot(failed.first, output, "hint-public")
            shot(failed.nth(1), output, "hint-private")
            shot(article, output, "feedback")
            article.get_by_text("과제로 돌아가기", exact=True).click()
        else:
            expect(article.get_by_text("+40점", exact=True)).to_be_visible()
            shot(article, output, "score-100")
    print("Student login, public examples, scores 60 and 100, prior 60 passed", flush=True)
    return submissions


def compare(page, base, doc, ids, output):
    first, last = ids
    assert page.goto(base + "/semester-results").ok
    with page.expect_download() as download:
        page.get_by_role("link", name="전체 학생 점수 CSV", exact=True).click()
    scores = list(csv.DictReader(StringIO(download.value.path().read_bytes().decode("utf-8-sig"))))
    assert {r["학번"] for r in scores} == {"990001", "990002", "990003"}
    for row in scores:
        for col in (doc["title"], "총점"):
            assert float(row[col]) == 100 if row["학번"] == "990001" else row[col] == ""
    shot(page.locator("section").filter(has=page.get_by_role("heading", name="학생별 과제 결과", exact=True)).last, output, "semester")
    page.get_by_role("row").filter(has_text="990001").get_by_role("link", name="과제별 점수·제출본", exact=True).click()
    page.get_by_role("link", name="접수 이력", exact=True).click()
    assert urlsplit(page.url).path.endswith("/submissions/" + last)
    header = page.locator(".review-head")
    expect(header.locator(".review-score strong")).to_have_text(["100 / 100", "60 / 100"])
    shot(header, output, "progress")
    history = page.locator("#review-history")
    expect(history).to_contain_text("+40")
    shot(history, output, "history")
    history.get_by_role("link", name="직전 제출과 코드 비교", exact=True).click()
    assert urlsplit(page.url).path.endswith("/submissions/" + last + "/compare/" + first)
    expect(page.locator(".diff-added, .diff-removed").first).to_be_visible()
    shot(page.locator(".compare-jump").locator("xpath=.."), output, "comparison")
    changes = page.get_by_test_id("submission-case-changes")
    expect(changes).to_contain_text("새로 통과 2개")
    shot(changes, output, "case-changes")
    shot(page.locator("#compare-files"), output, "diff")
    print("CSV, blank non-submitters, code comparison +40 passed", flush=True)


def check_course_navigation(teacher, student, base):
    """Follow actual links from the packaged HTML to both packaged Next pages."""
    from check_portal_navigation import keyboard

    expect(student.locator('nav[aria-label="학생 메뉴"] a')).to_have_count(4)
    tabs = student.locator('main nav[aria-label="수업 메뉴"]')
    expect(tabs.locator("a")).to_have_text(["실습 과제", "학습 자료", "내 점수"])
    expect(tabs.locator("a[aria-current=page]")).to_have_text("내 점수")
    teacher.locator(".ag-primary a[href='/instructor']").click()
    tasks = teacher.locator("nav.portal-navigation [data-task]")
    labels = tasks.locator("span:first-of-type").all_text_contents()
    assert "제출·채점 현황" in labels
    teacher.locator("[data-task=assignments]").click()
    teacher.locator("[data-course-choices] a").click()
    expect(teacher).to_have_url(base + "/assignments")
    teacher.locator("[data-task=results]").click()
    expect(teacher.get_by_test_id("result-row").first).to_be_visible()
    expect(tasks.locator("span:first-of-type")).to_have_text(labels)
    expect(teacher.locator(".ag-primary a")).to_have_text(["담당 수업"])
    expect(teacher.locator(".ag-utility a[href='/instructor/account']")).to_have_count(1)
    original = teacher.url
    skip = teacher.locator("a.skip-link")
    skip.focus()
    teacher.keyboard.press("Enter")
    expect(teacher.locator("main")).to_be_focused()
    assert teacher.url == original
    keyboard(teacher)
    teacher.locator("[data-task=classroom]").click()
    expect(teacher.locator("[data-stream=live]")).to_be_visible()
    expect(tasks.locator("span:first-of-type")).to_have_text(labels)
    teacher.locator("[data-task=home]").click()
    expect(teacher).to_have_url(base)
    expect(tasks.locator("span:first-of-type")).to_have_text(labels)
    return {"course_tasks": len(labels), "student_tabs": 3, "keyboard": True, "live_classroom": True}


def run(archive, lab, webroot, site, dest, edition_hash, handout=None, *, target=45, edition="standard"):
    sys.path[:0] = [str(site), str(HERE), str(ROOT / "scripts"), str(ROOT)]
    from autograde import instructor_web, python_lab_browser
    from autograde.asgi_server import create_asgi_server
    from autograde.instructor_identity import InstructorIdentityStore
    from check_workbook_portal import lesson
    from classroom_https import ClassroomHTTPS, check_portal
    from demo_python_class import classroom
    from faculty_live import certificate_flag, IMAGE
    from scripts.score_workshop.build import _row

    assert Path(instructor_web.__file__).resolve().is_relative_to(site)
    assert not any(Path(f.__file__).resolve().is_relative_to(ROOT / "src") for name, f in sys.modules.items()
                   if name.startswith("autograde.") and getattr(f, "__file__", None))
    row = _row("streak", 70)
    raw = b64decode(row["instructor"], validate=True)
    if handout:
        from scripts.streak_class import build
        # Keep the classroom handout immutable, including when a server has
        # changed. Recreate its public editor with the candidate's own runtime.
        lesson_data, = json.loads(row["studentJson"])
        template = python_lab_browser.read_template(lab, packaged=True)
        student_html = (handout / "student" / build.STUDENT).read_bytes()
        assert sha256(student_html).hexdigest() == "cd65dd721b422df8d01ba26d7867876a28983cd620bd304327e3be18e2a6418d"
        assert student_html == build.student_shell(template, lesson_data)
        assert (handout / "student/starter.zip").read_bytes() == b64decode(row["starter"], validate=True)
        raw = (handout / "faculty/instructor.zip").read_bytes()
    assert sha256(raw).hexdigest() == PIN
    with ZipFile(BytesIO(raw)) as package:
        assert sha256(package.read("starter.zip")).hexdigest() == STARTER
        assert package.read("starter.zip") == b64decode(row["starter"], validate=True)
    doc, starter, answers = lesson(raw)
    assert not os.environ.get("DOCKER_HOST") and subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        text=True, timeout=10).strip().startswith("unix:///")
    subprocess.run(["docker", "image", "inspect", IMAGE], check=True, timeout=15, stdout=subprocess.DEVNULL)
    teacher_password = secrets.token_urlsafe(32)
    proxy = ClassroomHTTPS(IMAGE, "native", webroot, http_server="uvicorn-asgi", worker_count=2)
    accounts = InstructorIdentityStore(archive.parent / "identities.sqlite", browser_auth=True)
    accounts.initialize()
    accounts.create("operator", "운영 담당", "admin", secrets.token_urlsafe(32))
    accounts.create("teacher", "실습 담당", "instructor", teacher_password)
    accounts.check_ready()
    with classroom(IMAGE, identities=accounts, proxy=proxy, server_factory=create_asgi_server) as session:
        origin = session[0].public_base_url
        assert urlsplit(origin).hostname == "127.0.0.1"
        ready = check_portal(*session[:2])
        accounts.set_grant("teacher", session[2], allowed=True)
        root = session[5].paths.root
        template = root / "python-lab" / python_lab_browser.PAGE
        template.parent.mkdir()
        template.write_bytes(python_lab_browser.read_template(lab, packaged=True))
        base = origin + f"/courses/{session[2]}/instructor"
        errors = []

        def page(browser):
            tab = browser.new_page(locale="ko-KR", timezone_id="Asia/Seoul", service_workers="block",
                                   reduced_motion="reduce", viewport={"width": 1200, "height": 960})
            tab.set_default_timeout(12000)

            def local(route):
                if route.request.url.startswith(origin + "/"):
                    return route.continue_()
                errors.append("external")
                return route.abort()

            tab.context.route("**/*", local)
            tab.context.on("weberror", lambda _: errors.append("browser error"))
            tab.context.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            return tab

        with sync_playwright() as pw, pw.chromium.launch(
                channel="chrome", headless=True, chromium_sandbox=True, args=["--no-proxy-server", certificate_flag(proxy)]) as browser:
            teacher = page(browser)
            assert teacher.goto(origin + "/instructor/login").ok
            login = teacher.locator('form[action="/instructor/login"]')
            login.locator("[name=username]").fill("teacher")
            login.locator("[name=password]").fill(teacher_password)
            login.locator("button").click()
            teacher.wait_for_url(origin + "/instructor")
            assignment, practice = teach(teacher, base, session, raw, doc, starter, answers, dest)
            student = page(browser)
            exports = offline_exports(browser, handout, answers, archive.parent) if handout else None
            ids = learn(student, session, assignment, doc, starter, answers, dest, exports)
            teacher.bring_to_front()
            navigation = check_course_navigation(teacher, student, base) if target is None else None
            compare(teacher, base, doc, ids, dest)
            assert not errors, errors
            result = dict(synthetic=True, https_loopback=True, title=doc["title"], version=f"R10.49.{target}",
                          backend="wheel", next_built=True, readiness=ready,
                          grader=IMAGE, chrome=browser.version, instructor_sha256=PIN, starter_sha256=STARTER,
                          practice_download_sha256=practice, single_draft=True, validated_scores=[100, 60],
                          explicit_publications=1, browser_practice=[2, 3], submissions=[60, 100], previous_best=60,
                          two_hints=True, private_io_visible=False, csv_graded=1, csv_non_submitters_blank=2,
                          teacher_code_comparison=True, score_change=40, external_requests=0, production_approved=False)
            result[edition + "_sha256"] = edition_hash
            if target is None:
                result.update(version="portal-trial-" + edition_hash[:12], navigation=navigation)
            if target in (None, 46):
                result.update(edition=edition, google_login_exercised=False)
            if handout:
                result["student_html_sha256"] = sha256((handout / "student" / build.STUDENT).read_bytes()).hexdigest()
                result["downloaded_main_py_submitted"] = len(exports)
    assert not root.exists() and not proxy.ca_path.exists()
    return result


def main():
    if not sys.flags.isolated or not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Run Python 3.12 -IB")
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--offline", type=Path, required=True)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--target", type=int, choices=(45, 46))
    selection.add_argument("--candidate-sha256", help="Trusted digest from a local portal trial build")
    parser.add_argument("--edition", choices=("standard", "google"), default="standard")
    parser.add_argument("--handout", type=Path, help="Use the shipped instructor ZIP and the offline editor's two downloads.")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_bicycle_institution as installer
    if args.candidate_sha256 is not None:
        if not re.fullmatch("[0-9a-f]{64}", args.candidate_sha256):
            parser.error("Expected an independent lowercase SHA-256 for the trial")
        from build_workbook_institution import _read_edition
        raw, lab, pin = _read_edition(args.server.resolve(strict=True), args.edition,
                                      {args.edition: args.candidate_sha256})
        with tarfile.open(fileobj=BytesIO(raw)) as archive:
            receipt = json.load(archive.extractfile("Autograde-Institution-Python/RELEASE.json"))
        assert receipt["trial"] is True and receipt["production_approved"] is False
        assert receipt.get("google_client_available", False) is (args.edition == "google")
    else:
        args.target = args.target or 45
        if args.target == 46:
            import build_fast_classroom as release
        else:
            import build_quiz_recovery_institution as release
        raw, lab, pin = release.read_verified(args.server.resolve(strict=True), args.edition)
    dest = args.output.absolute()
    dest.mkdir(mode=0o700)
    with TemporaryDirectory() as tmp:
        temp = Path(tmp).resolve()
        source = temp / "Autograde-Institution-Python/source"
        with tarfile.open(fileobj=BytesIO(raw)) as t:
            for m in t:
                if m.isfile() and m.name.startswith(("Autograde-Institution-Python/source/web/",
                                                     "Autograde-Institution-Python/source/src/autograde/web_tokens.css")):
                    t.extract(m, temp, filter="data")
        webroot = source / "web"
        env = {**os.environ, "NEXT_TELEMETRY_DISABLED": "1", "npm_config_offline": "true"}
        subprocess.run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--cache",
                        args.offline.resolve(strict=True) / "npm"], cwd=webroot, env=env, check=True, timeout=90)
        subprocess.run(["npm", "run", "build"], cwd=webroot, env=env, check=True, timeout=180)
        archive = temp / (args.edition + ".tar.gz")
        archive.write_bytes(raw)
        template = temp / "Autograde-Python-Lab.zip"
        template.write_bytes(lab)
        with installer.installed_site(installer.builder(), archive, args.offline.resolve(strict=True) / "wheels") as (site, _):
            result = run(archive, template, webroot, site, dest, pin, args.handout,
                         target=args.target, edition=args.edition)
    assert not temp.exists()
    result["temporary_class_removed"] = True
    result["screenshots"] = {f.name: sha256(f.read_bytes()).hexdigest() for f in sorted(dest.glob("*.png"))}
    (dest / "check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
