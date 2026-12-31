"""Exercise a newly authored lesson alongside the existing graded Mac rehearsal."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect


def author(trial, output):
    """The instructor's authoring tool must work offline, with no classroom cookies."""
    control = trial.control
    control.locator("#author").click()
    expect(control.locator("#status")).to_contain_text("과제 제작 창")
    page = trial.editor
    assert not page.context.cookies()
    assert page.evaluate("typeof window.facultyAction") == "undefined"
    expect(page.locator("#preset")).to_have_value("bicycle")
    page.locator("#title").fill("2주차 · 자전거 이용료")
    page.locator("#studio-check").click()
    page.locator("#studio-start").click()
    expect(page.locator("#studio-preview")).to_be_visible(timeout=75_000)
    page.set_viewport_size(dict(width=1366, height=940))
    page.screenshot(path=output / "studio.png")
    page.locator("#studio-preview").click(timeout=75_000)
    page.locator("#close").click()
    page.locator("#approve").check()
    page.locator("#download").click()
    control.bring_to_front()
    expect(control.locator("#prepared")).to_be_visible(timeout=12000)
    expect(control.locator("#prepared-title")).to_have_text("2주차 · 자전거 이용료")
    stale = trial.prepared.token
    page.bring_to_front()
    page.locator('button[data-step="problem"]').click()
    page.locator("#title").fill("다음 과제")
    assert not trial.lesson_action("prepared:" + stale)["ok"]
    control.bring_to_front()
    expect(control.locator("#prepared")).to_be_hidden(timeout=12_000)
    expect(control.locator("#prepared-title")).to_have_text("")
    page.bring_to_front()
    page.locator("#title").fill("2주차 · 자전거 이용료")
    page.locator("#studio-check").click()
    page.locator("#studio-start").click()
    page.locator("#studio-preview").click(timeout=75_000)
    page.locator("#close").click()
    page.locator("#approve").check()
    page.locator("#download").click()
    control.bring_to_front()
    expect(control.locator("#prepared")).to_be_visible(timeout=12_000)
    assert trial.prepared.token != stale
    assert not trial.lesson_action("prepared:" + stale)["ok"]
    print("PASS · edited lesson invalidates previous ZIP, new save has a distinct one-use token", flush=True)
    control.set_viewport_size(dict(width=1366, height=940))
    control.screenshot(path=output / "prepared.png", full_page=True)
    assert not page.context.cookies()


def open_role(trial, role):
    control = trial.control
    control.bring_to_front()
    control.locator("#" + role).click()
    expect(control.locator("#status")).to_contain_text("창을 열었습니다", timeout=15_000)
    page = trial.views["teacher" if role == "import" else role]
    assert page.evaluate("typeof window.facultyAction") == "undefined"
    return page


def publish(trial, origin, output, imported=None, *, desk_setup=False):
    # Preserve an earlier, unfinished import and never POST on the author's behalf.
    previous = open_role(trial, "import")
    previous.locator("[name=due_at]").fill("2099-11-10T10:10")
    sent = []
    previous.context.on("request", lambda req: sent.append(req.url) if req.method == "POST" else None)
    if imported is None:
        stale = trial.prepared.token
        trial.control.bring_to_front()
        trial.control.locator("#prepared").click()
        expect(trial.control.locator("#status")).to_contain_text("교수자 창")
        assert not trial.lesson_action("prepared:" + stale)["ok"]
        page = trial.views["teacher"]
        assert page is not previous and page.context is previous.context
    else:
        page = previous
        page.locator('form[action$="/assignments/import"] [name=file]').set_input_files(imported)
    assert not sent
    expect(previous.locator("[name=due_at]")).to_have_value("2099-11-10T10:10")
    form = page.locator('form[action$="/assignments/import"]')
    form.locator("[name=due_at]").fill("2099-12-20T13:50")
    assert form.locator("[name=file]").evaluate("input => input.files.length") == 1
    form.get_by_role("button", name="저장 전 확인").click()
    expect(form.locator("[data-import-summary]")).to_contain_text("2주차 · 자전거 이용료")
    page.set_viewport_size(dict(width=1366, height=1080))
    form.evaluate("form => form.scrollIntoView({block: 'center', behavior: 'instant'})")
    assert page.locator(".skip-link").evaluate("a => a.getBoundingClientRect().bottom <= 0")
    form.screenshot(path=output / "zip-review.png")
    assert open_role(trial, "import") is page
    form.get_by_role("button", name="비공개 초안으로 가져오기").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    draft = urlsplit(page.url).path.rsplit("/", 1)[1]
    assert len(trial.lesson_action("progress")["lessons"]) == 1
    assert not trial.lesson_action("select:" + draft)["ok"]
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    expect(page.locator("[data-student-preview-link]")).to_be_visible(timeout=130_000)
    publish = page.locator('form[action$="/publish"]')
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    assignment = trial.admin.get_draft(trial.course, draft)["published_assignment_id"]
    assert assignment and assignment != trial.assignment
    path = f"/courses/{trial.course}/instructor/assignments/{assignment}"
    if desk_setup:
        control = trial.control
        control.bring_to_front()
        expect(control.locator("#new-title")).to_contain_text("2주차 · 자전거 이용료", timeout=12_000)
        expect(control.locator("#lesson")).to_have_value(trial.assignment)
        expect(control.locator("#a-score")).to_contain_text("60점")
        control.locator("#switch-new").click()
        expect(control.locator("#lesson")).to_have_value(assignment)
        expect(control.locator("#a-score")).to_have_text("미제출")
        expect(control.locator("#review")).to_be_hidden()
        expect(control.locator("#a-activity")).to_be_hidden()
        expect(control.locator("#new-lesson")).to_be_hidden()
        expect(control.locator("#setup-status")).to_contain_text("연습 ZIP 배포 및 웹 공식 제출")
        control.screenshot(path=output / "permissions.png", full_page=True)
        control.locator("#settings").click()
        expect(control.locator("#status")).to_contain_text("권한 설정", timeout=15_000)
        before, page = page, trial.views["teacher"]
        assert page is not before and not before.is_closed()
        expect(page).to_have_url(origin + path + "#browser-setup")
    else:
        assert page.goto(origin + path).ok
    form = page.get_by_test_id("browser-setup")
    for name in ("confirm_practice", "confirm_web"):
        checkbox = form.locator("[name=" + name + "]")
        expect(checkbox).not_to_be_checked()
        checkbox.check()
    form.get_by_role("button").click()
    expect(page.locator("#browser-setup").get_by_role("heading")).to_contain_text("2/2")
    page.locator("#browser-setup").screenshot(path=output / "setup-ready.png")
    if desk_setup:
        control.bring_to_front()
        expect(control.locator("#setup")).to_be_hidden(timeout=12_000)
        expect(control.locator("#lesson")).to_have_value(assignment)
        expect(control.locator("#a-purpose")).to_have_text("실습하고 답안 제출")
        print("PASS · new lesson offered, manual switch, permission link, action refreshed")
    return assignment


def exercise(trial, second, output, submission=None):
    control = trial.control
    menu = control.locator("#lesson")

    def choose(key, score):
        control.bring_to_front()
        menu.select_option(value=key, timeout=12_000)
        expect(control.locator("#a-score")).to_have_text(score)
        expect(menu).to_have_value(key)

    choose(second, "미제출")
    expect(control.locator("#lesson-title")).to_contain_text("2주차 · 자전거 이용료")
    expect(control.locator("#my-steps")).to_be_visible()
    expect(control.locator("#seed-steps")).to_be_hidden()
    student = open_role(trial, "a")
    student.get_by_role("button", name="나중에 선택", exact=True).click()
    card = student.locator(f'article[data-assignment="{second}"]')
    get = card.get_by_test_id
    if submission is None:
        get("practice-open").click()
        source = (trial.materials / "2-100.py").read_text()
        get("practice-editor-code").fill(source)
    choose(trial.assignment, "1차 60점")
    seed = open_role(trial, "a")
    assert seed is not student and seed.context is student.context
    old = seed.locator(f'article[data-score-assignment="{trial.assignment}"]')
    expect(old.locator("dd").first).to_have_text("60 / 100점")
    choose(second, "미제출")
    assert open_role(trial, "a") is student
    if submission is None:
        expect(get("practice-editor-code")).to_have_value(source)
        get("practice-editor-run").click()
        expect(get("practice-editor-results")).to_have_text("3 / 3 통과", timeout=30_000)
        get("practice-editor-use").click()
    else:
        get("web-submission-open").click()
        get("web-submission-file").set_input_files(submission)
        expect(get("web-submission-preview")).to_have_text(submission["buffer"].decode())
        get("web-submission-preview").screenshot(path=output / "code-preview.png")
    expect(control.locator("#a-score")).to_have_text("미제출")
    expect(get("web-submission-send")).to_be_disabled()
    get("web-submission-confirm").check()
    with student.expect_response("**/assignments/" + second + "/submissions") as response:
        get("web-submission-send").click()
    assert response.value.status == 202
    result = student.locator(f'article[data-score-assignment="{second}"]')
    expect(result.locator("dd").first).to_have_text("100 / 100점", timeout=60_000)
    control.bring_to_front()
    expect(control.locator("#a-score")).to_have_text("1차 100점", timeout=12_000)
    expect(control.locator("#teacher-score")).to_have_text("제출 1명 · 미제출 2명")
    for role in ("b", "c"):
        expect(control.locator("#" + role + "-score")).to_have_text("미제출")
    for width in (320, 375, 768, 1366):
        control.set_viewport_size(dict(width=width, height=930))
        assert control.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if width in (375, 1366):
            control.screenshot(path=output / f"lesson-{width}.png", full_page=True)
    teacher = open_role(trial, "teacher")
    assert teacher.context != student.context
    all_rows = teacher.get_by_test_id("result-row")
    expect(all_rows.filter(has_text="990001")).to_contain_text("100")
    expect(all_rows.filter(has_text="990003")).to_contain_text("미제출")
    choose(trial.assignment, "1차 60점")
    choose(second, "1차 100점")
    trial.admin.archive_release(trial.course, second)
    expect(menu).to_have_value("", timeout=12_000)
    expect(control.locator("#teacher")).to_be_disabled()
    expect(control.locator("#a-score")).to_have_text("—")
    assert not control.evaluate("async id => (await window.facultyAction('select:' + id)).ok", second)
    choose(trial.assignment, "1차 60점")
    assert not trial.errors


def reviewed_downloads(folder):
    # Only the exact synthetic exercise from check_portable_authoring can be
    # approved for grading, regardless of what else is in the download folder.
    def attachment(relative, mime, expected):
        path = folder / relative
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 32_768:
            raise ValueError("시연용 내려받기 기록이 필요합니다.")
        data = path.read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError("검토한 모의 수업 파일과 다릅니다.")
        return dict(name=path.name, mimeType=mime, buffer=data)

    lesson = attachment("instructor-only/Autograde-Instructor-Python.zip", "application/zip",
                        "eed5a624a6becfc0167b235b68fd0f8feee0e200a6c0cec72422bb1a83bfbbac")
    source = attachment("student-work/main.py", "text/x-python",
                        "97171cfcff2340571b27e6dd9ccb5e3f496d68f5e012f782ce877a7dc048d1aa")
    return lesson, source


def verify(home, output, portable=None, *, desk_setup=False):
    imported, submission = reviewed_downloads(portable) if portable else (None, None)
    runtime = home.resolve(strict=True) / ".live"
    for line in (runtime / "preview-inputs.sha256").read_text().splitlines():
        digest, filename = line.split("  ", 1)
        source = (runtime / filename).resolve(strict=True)
        assert source.is_relative_to(runtime) and sha256(source.read_bytes()).hexdigest() == digest
    sys.path.insert(0, str(runtime))
    import faculty_feedback_live as run
    assert run.HERE == runtime
    output.mkdir(mode=0o700)
    with run.start(check=True) as trial:
        temp = trial.materials.parent
        if imported is None:
            author(trial, output)
            print("PASS · offline instructor ZIP", flush=True)
        second = publish(trial, trial.origin, output, imported, desk_setup=desk_setup)
        print("PASS · draft, grading verification, publication and browser permissions", flush=True)
        exercise(trial, second, output, submission)
        if desk_setup and not portable:
            trial.control.bring_to_front()
            trial.control.locator("#end").click()
            # The original and re-saved instructor downloads survive in separate
            # folders, even though only the second one was eligible for import.
            downloads = trial.materials / "받은 파일" / run.live.PEOPLE["teacher"]
            copies = list(downloads.glob("*/Autograde-Instructor-Python.zip"))
            assert len(copies) == 2 and copies[0].read_bytes() == copies[1].read_bytes()
            expect(trial.control.locator("#end-files")).to_contain_text("임시 다운로드 2건")
            trial.control.locator("#view-files").click()
            expect(trial.control.locator("#status")).to_contain_text("Finder")
            assert trial.active()
        if submission:
            print("PASS · portable instructor ZIP and saved main.py, accepted, 100/100 for both roles")
    assert not temp.exists()
    print("PASS · scoped work, practice, submission, scores, withdrawal and cleanup")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions are required.")
    parser = ArgumentParser()
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--feedback", type=Path, help="Optional matching --seat-cycle evidence for the combined guide")
    mode.add_argument("--portable", type=Path, help="Output folder of check_portable_authoring.py")
    parser.add_argument("--desk-setup", action="store_true", help="Check new assignment handoff and permissions from the desk")
    args = parser.parse_args()
    verify(args.home, args.evidence, args.portable, desk_setup=args.desk_setup)
    if args.feedback:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from feedback_rehearsal_guide import write_guide
        write_guide(args.feedback, args.evidence / "수업 시연 안내.html",
                    followup=True, guided=True, assignment=args.evidence, desk=args.desk_setup)
