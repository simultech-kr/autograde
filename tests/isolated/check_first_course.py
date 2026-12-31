"""From an empty institutional database through the first web submission. Uses no real identities."""
from argparse import ArgumentParser
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(Path(__file__).resolve().parent)]
from faculty_live import IMAGE, certificate_flag
from first_course_server import first_course_server, login_admin, enroll_instructor

TITLE = "Python 기초 실습"
NUMBER = "0012701"


def create_class(admin, session):
    codes = login_admin(admin, session)
    form = admin.locator("#course-registration form")
    for name, value in dict(name=TITLE, code="cs127", year="2027", section="02").items():
        form.locator(f"[name={name}]").fill(value)
    form.locator("[name=semester]").select_option("1")
    form.locator("button[type=submit]").click()
    expect(admin.get_by_test_id("course-start")).to_be_visible()
    path = urlsplit(admin.url).path
    assert re.fullmatch("/courses/[a-z0-9_-]+/instructor", path)
    return path, codes


def permission_setup(admin, session, base, codes, teacher, output):
    password = secrets.token_urlsafe(24)
    section = base.split("/")[2]
    admin.get_by_test_id("course-start").get_by_role("link", name="담당 교수자 배정").click()
    assert admin.url == session.origin + f"/instructor/accounts?course_key={section}#course-grants"
    expect(admin.get_by_test_id("grant-context")).to_contain_text(TITLE)
    expect(admin.get_by_test_id("grant-context")).to_contain_text("02분반")
    expect(admin.get_by_test_id("grant-return")).to_have_attribute("href", base)
    admin.locator('#grant-course a[href="#create-account"]').click()
    assert urlsplit(admin.url).fragment == "create-account"
    form = admin.locator('form:has(input[name=action][value=create])')
    form.locator("[name=username]").fill("python_teacher")
    form.locator("[name=display_name]").fill("담당 교수")
    form.locator("[name=role]").select_option("instructor")
    form.locator("[name=new_password]").fill(password)
    form.locator("[name=current_password]").fill(session.admin_password)
    form.locator("[name=factor]").fill(next(codes))
    form.locator("button").click()
    route = urlsplit(admin.url)
    fields = parse_qs(route.query)
    assert route.path == "/instructor/accounts" and route.fragment == "course-grants"
    assert fields.get("course_key") == [section] and len(fields["account"]) == 1
    assert password not in admin.url and "python_teacher" not in admin.url
    target = admin.locator("#grant-course form")
    expect(target.locator("[name=username]")).to_have_value("python_teacher")
    expect(target.locator("[name=course_key]")).to_have_value(section)
    expect(target.locator("[name=factor]")).to_have_value("")
    expect(target.locator("[name=current_password]")).to_have_value("")
    expect(admin.locator("#revoke-course")).not_to_contain_text(TITLE)
    expect(admin.get_by_test_id("grant-context")).to_contain_text("02분반")
    expect(admin.get_by_test_id("grant-status")).to_contain_text("미배정 상태")
    expect(admin.get_by_test_id("grant-status").locator(".grant-badge")).to_have_text("미배정")
    capture(admin.get_by_test_id("grant-context"), "pending", output)
    capture(admin.locator("#grant-course"), "grant", output)
    target.locator("[name=current_password]").fill(session.admin_password)
    target.locator("[name=factor]").fill(next(codes))
    target.locator("button").click()
    expect(admin.locator("#revoke-course")).to_contain_text(TITLE)
    status = admin.get_by_test_id("grant-status")
    expect(status).to_contain_text("배정되어 있습니다")
    expect(status.locator(".grant-badge")).to_have_text("배정 완료")
    expect(status).to_contain_text("담당 교수")
    assert admin.reload().ok
    expect(status).to_contain_text("배정되어 있습니다")
    capture(admin.get_by_test_id("grant-context"), "assigned", output)
    admin.get_by_test_id("grant-return").click()
    expect(admin.get_by_test_id("course-start")).to_be_visible()
    assert urlsplit(admin.url).path == base
    factors = enroll_instructor(teacher, session, "python_teacher", password)
    teacher.locator(f'a[href="{base}"]').first.click()
    expect(teacher.get_by_test_id("course-start")).to_be_visible()
    expect(teacher.locator('a[href^="/instructor/accounts"]')).to_have_count(0)
    return password, factors


def capture(panel, name, folder):
    page = panel.page
    if panel.get_attribute("data-testid") == "course-start":
        for width in (320, 375, 600, 601, 768, 800, 801, 1024, 1100, 1101, 1366):
            page.set_viewport_size({"width": width, "height": 1000})
            expect(panel.locator(".primary:visible")).to_have_count(1)
            aligned = panel.evaluate("""root => {
                const steps = Array.from(root.querySelectorAll('ol > li'), el => el.getBoundingClientRect());
                if (steps.length !== 5 || document.documentElement.scrollWidth > innerWidth) return false;
                const stacked = innerWidth <= 800;
                return steps.every((step, i) =>
                    Math.abs(step[stacked ? 'x' : 'y'] - steps[0][stacked ? 'x' : 'y']) < 1 &&
                    Math.abs(step.width - steps[0].width) < 1 &&
                    (!i || (stacked ? step.top >= steps[i - 1].bottom : step.left >= steps[i - 1].right))
                );
            }""")
            assert aligned, (name, width)
    for width, theme in ((375, "dark"), (1366, "light")):
        page.set_viewport_size({"width": width, "height": 1000})
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        panel.screenshot(path=folder / f"{name}-{width}.png", animations="disabled")


def setup_roster(teacher, base, output, *, seats=2, omit_first=False):
    assert 2 <= seats <= 40
    numbers = [f'{int(NUMBER) + i:07d}' for i in range(seats)]
    if omit_first:
        numbers = numbers[1:]
    panel = teacher.get_by_test_id("course-start")
    expect(panel.locator("[data-course-invitation]")).to_have_count(0)
    capture(panel, "prepare", output)
    panel.get_by_role("link", name="수강 명단 등록", exact=True).click()
    form = teacher.locator("#roster-management form")
    form.locator("[name=file]").set_input_files({
        "name": "roster.csv", "mimeType": "text/csv",
        "buffer": ("\ufeff학번\r\n" + "\r\n".join(numbers) + "\r\n").encode()})
    form.locator("button").click()
    confirm = teacher.locator('form[action$="/roster/confirm"]')
    capture(confirm.locator(".."), "roster", output)
    confirm.locator("[name=confirm]").check()
    confirm.locator("button").click()
    expect(teacher.locator(".registration-complete")).to_contain_text(f"추가 {len(numbers)}명")
    teacher.locator('a[href$="/settings#course-status"]').first.click()
    status = teacher.locator("#course-status")
    expect(status).to_contain_text("되돌릴 수 없습니다")
    status.locator("[name=confirm]").check()
    status.get_by_role("button", name="수업 운영 시작").click()
    expect(panel).to_contain_text(f"등록 {len(numbers)}명")
    expect(panel).to_contain_text("이용 가능 0명")
    if omit_first:
        expect(panel.locator("[data-course-invitation][open]")).to_be_visible()
        expect(panel.locator("[data-copy-notice].primary")).to_be_visible()
        expect(panel.locator(".primary:visible")).to_have_count(1)
    elif not panel.locator("[data-course-invitation]").evaluate("el => el.open"):
        panel.locator("[data-course-invitation] summary").click()
    invite = panel.locator("[data-handoff-url]").input_value()
    assert urlsplit(invite).path == "/app/student" and urlsplit(invite).query == "course_key=" + base.split("/")[2]
    notice = panel.locator("[data-handoff-notice]").input_value()
    assert invite in notice and TITLE in notice and "02분반" in notice and NUMBER not in notice
    expect(panel).to_contain_text("현재 컴퓨터에서만")
    capture(panel, "invite", output)
    # Never replace the host user's clipboard. Exercise success and denial in the test tab only.
    teacher.evaluate("""() => Object.defineProperty(navigator, "clipboard", {configurable:true,
        value:{writeText:async value => {window.testCopy = value}}})""")
    panel.locator("[data-copy-notice]").click()
    assert teacher.evaluate("window.testCopy") == notice
    teacher.evaluate("""() => Object.defineProperty(navigator, "clipboard", {value:undefined})""")
    if omit_first:
        panel.locator("[data-copy-notice]").click()
        expect(panel.locator("[data-handoff-notice]")).to_be_visible()
        expect(panel.locator("[data-handoff-notice]")).to_be_focused()
        assert panel.locator("[data-handoff-notice]").evaluate(
            "field => field.selectionStart === 0 && field.selectionEnd === field.value.length"
        )
    panel.locator("[data-copy-url]").click()
    expect(panel.locator("[data-handoff-status]")).to_contain_text("선택된 내용")
    expect(panel.locator("[data-handoff-url]")).to_be_focused()
    return invite


def change_roster(teacher, base, *, remove=False):
    """Use only the synthetic section created in this test."""
    assert urlsplit(teacher.url).path.startswith(base)
    repair = teacher.context.new_page()
    try:
        assert repair.goto(base + "/registrations").ok
        form = repair.locator("#roster-management form")
        form.locator("[name=file]").set_input_files({
            "name": "addition.csv", "mimeType": "text/csv",
            "buffer": ("student_key\n" + ("0012702" if remove else NUMBER) + "\n").encode()})
        form.locator("select[name=mode]").select_option("replace" if remove else "add")
        form.locator("button").click()
        confirm = repair.locator('form[action$="/roster/confirm"]')
        confirm.locator("[name=confirm]").check()
        confirm.locator("button").click()
        expect(repair.locator(".registration-complete")).to_contain_text("허용 명단 제외 1명" if remove else "추가 1명")
    finally:
        repair.close()


def fix_missing_roster(teacher, base, card, output=None):
    expect(card).to_contain_text("명단 확인 대기")
    expect(card.locator("[name=token]")).to_have_count(0)
    if output is not None:
        capture(card, "roster-wait", output)
    change_roster(teacher, base)
    card.get_by_role("button", name="수강 상태 다시 확인", exact=True).click()
    expect(card).to_contain_text("계정 활성화 대기")
    expect(card).not_to_contain_text("명단 확인 대기")
    if output is not None:
        capture(card, "activation-ready", output)


def enroll(teacher, student, base, invite, output, *, check_queue=False, verification=False, missing_roster=False):
    check_queue = check_queue or verification
    assert student.goto(invite).ok
    student.get_by_role("button", name="회원가입", exact=True).click()
    student.locator("input[name=student_key]").fill(NUMBER)
    password = secrets.token_urlsafe(20)
    student.locator("input[name=password]").fill(password)
    student.get_by_role("button", name="가입하고 수업 선택").click()
    card = student.get_by_test_id("linked-enrollment")
    expect(card).to_contain_text(TITLE)
    expect(card).to_contain_text("02분반")
    assert student.url == invite
    capture(card, "join", output)
    card.get_by_role("button", name="이 수업 수강 신청").click()
    if missing_roster:
        fix_missing_roster(teacher, base, card, output)
        assert student.url == invite
    expect(card.locator("[name=token]")).to_be_visible()
    panel = teacher.get_by_test_id("course-start")
    overview = panel.get_by_test_id("course-verification")
    if verification:
        expect(overview).to_contain_text("발급 대기 0명")
        overview.get_by_role("link", name="수강 상태 새로고침").click()
        expect(overview).to_contain_text("발급 대기 1명")
        expect(panel).not_to_contain_text(NUMBER)
        capture(panel, "activation-needed", output)
        overview.get_by_role("link", name="발급 대기 1명").click()
        expect(teacher.locator('select[name=status]')).to_have_value("issue_needed")
    else:
        panel.get_by_role("link", name="학생 명단 관리").click()
    queue = teacher.locator('[data-verification-queue]')
    if check_queue:
        expect(queue).to_contain_text("입력 대기 0명")
        queue.get_by_role("link", name="발급 대기 1명").click()
        expect(teacher.locator('.roster-list-heading')).to_contain_text('검색 결과 1명')
        capture(queue, "queue", output)
    teacher.locator(f'a[href*="student_key={NUMBER}"][href$="#identity-code"]').click()
    code = teacher.locator('form[action$="/registrations/code"]')
    assert code.locator("[name=student_key]").input_value() == NUMBER
    code.locator("[name=reason]").fill("합성 수강 명단 대조")
    code.locator("[name=confirm]").check()
    code.locator("button").click()
    receipt = teacher.locator(".registration-complete")
    field = receipt.locator("input[readonly]")
    if check_queue:
        expect(field).to_be_hidden()
        # Never capture a receipt, a recovery code or a credential, even in synthetic screenshots.
        receipt.locator("summary").click()
        expect(field).to_be_visible()
        receipt.locator('[data-select-code]').click()
        assert field.evaluate("e => e.selectionStart === 0 && e.selectionEnd === e.value.length")
        teacher.emulate_media(media="print")
        expect(field).to_be_hidden()
        teacher.emulate_media(media="screen")
        teacher.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(field).to_be_hidden()
    token = field.input_value()
    if missing_roster:
        # Emulate a correction arriving between issuance and redemption. Never
        # capture a filled code field and never pass a credential into a URL.
        change_roster(teacher, base, remove=True)
        card.locator("[name=token]").fill(token)
        with student.expect_response("**/student/api/activate") as failed:
            card.get_by_role("button", name="계정 활성화").click()
        assert failed.value.status == 403
        assert failed.value.json()["error"]["code"] == "activation_status_changed"
        fix_missing_roster(teacher, base, card)
        assert student.url == invite
        assert not card.locator("[name=token]").input_value()
        assert teacher.goto(base + "/registrations?student_key=" + NUMBER + "#identity-code").ok
        assert code.locator("[name=student_key]").input_value() == NUMBER
        code.locator("[name=reason]").fill("합성 명단 변경 뒤 본인 재확인")
        code.locator("[name=confirm]").check()
        code.locator("button").click()
        receipt.locator("summary").click()
        replacement = field.input_value()
        assert replacement != token
        token = replacement
        print("PASS · membership changed after issuance, session rechecked and fresh code issued", flush=True)
    if check_queue:
        assert token.startswith("ACT1-")
        if verification:
            assert teacher.goto(base).ok
            expect(overview).to_contain_text("발급 대기 0명")
            expect(overview).to_contain_text("입력 대기 1명")
            expect(panel).not_to_contain_text(NUMBER)
            assert token not in teacher.content()
            capture(panel, "activation-issued", output)
            overview.get_by_role("link", name="입력 대기 1명").click()
            expect(teacher.locator('select[name=status]')).to_have_value("awaiting_entry")
        else:
            receipt.get_by_role("link", name="입력 대기 확인").click()
        expect(queue).to_contain_text('발급 대기 0명')
        expect(queue).to_contain_text('입력 대기 1명')
        expect(teacher.locator('.roster-list-heading')).to_contain_text('검색 결과 1명')
        assert token not in teacher.content()
    card.locator("[name=token]").fill(token)
    card.get_by_role("button", name="계정 활성화").click()
    expect(card).to_have_count(0)
    assert student.url == invite
    if check_queue:
        queue.get_by_role("link", name="입력 대기 1명").click()
        expect(queue).to_contain_text("입력 대기 0명")
        expect(teacher.locator('.roster-list-heading')).to_contain_text('검색 결과 0명')
    assert teacher.goto(base).ok
    expect(panel).to_contain_text("이용 가능 1명")
    if verification:
        expect(overview).to_contain_text("발급 대기 0명")
        expect(overview).to_contain_text("입력 대기 0명")
    return password


def check_connections(teacher, base, output):
    """Each count must lead to exactly the remaining synthetic student."""
    panel = teacher.get_by_test_id("course-connections")
    expect(panel).to_contain_text("현재 명단 2명 중 1명 이용 가능")
    expect(panel).not_to_contain_text(NUMBER)
    expect(panel).not_to_contain_text("0012702")
    capture(teacher.get_by_test_id("course-start"), "connections", output)
    panel.get_by_role("link", name="명단 확인 필요 1명 보기").click()
    expect(teacher.locator('select[name=status]')).to_have_value("listed_waiting")
    expect(teacher.locator(".roster-list-heading")).to_contain_text("검색 결과 1명")
    listing = teacher.locator(".student-roster-product")
    expect(listing).not_to_contain_text(NUMBER)
    expect(listing).to_contain_text("0012702")
    expect(listing).to_contain_text("회원 가입 필요")
    capture(teacher.locator(".roster-list-panel"), "waiting", output)
    teacher.go_back()
    expect(panel).to_be_visible()


def publish(teacher, base, output, *, readiness=False):
    teacher.get_by_test_id("course-start").get_by_role("link", name="새 과제 만들기").click()
    teacher.locator("[data-python-quick-start] form button").click()
    teacher.locator("[name=trusted_code]").check()
    teacher.locator('form[action$="/checks"] button[type=submit]').click()
    expect(teacher.locator("[data-student-preview-link]")).to_be_visible(timeout=90_000)
    form = teacher.locator('form[action$="/publish"]')
    form.locator("[name=confirm]").check()
    form.locator("button[type=submit]").click()
    expect(teacher.locator("#draft-publish")).to_contain_text("공개 완료")
    assert teacher.goto(base).ok
    expect(teacher.get_by_test_id("course-start")).to_contain_text("진행 중 1개")
    if readiness:
        setup = teacher.get_by_test_id("python-readiness")
        expect(setup).to_contain_text("설정 확인 1개")
        capture(setup, "browser-needed", output)
        setup.get_by_role("link", name=re.compile("실습 설정")).click()
        assert urlsplit(teacher.url).fragment == "browser-setup"
    else:
        teacher.locator(".ui-assignment-list a").first.click()
    assignment = urlsplit(teacher.url).path.split("/")[-1]
    form = teacher.get_by_test_id("browser-setup")
    for field in ("confirm_practice", "confirm_web"):
        form.locator(f"[name={field}]").check()
    form.get_by_role("button").click()
    expect(teacher.locator("#browser-setup").get_by_role("heading")).to_contain_text("2/2")
    capture(teacher.locator("#browser-setup"), "access", output)
    if readiness:
        assert teacher.goto(base).ok
        expect(setup).to_contain_text("연습 ZIP 배포와 웹 공식 제출이 모두 허용")
        expect(setup.get_by_role("link")).to_have_count(0)
        capture(setup, "browser-ready", output)
    return assignment


def exercise(student, invite, assignment, output, *, interrupt=None):
    assert student.goto(invite).ok
    student.get_by_role("button", name="나중에 선택", exact=True).click()
    card = student.locator(f'article[data-assignment="{assignment}"]')
    get = card.get_by_test_id
    get("practice-open").click()
    result = student.locator(f'article[data-score-assignment="{assignment}"]')
    prefix = "x, y = map(int, input().split())\n"
    original = prefix + "print(abs(x + y))\n"
    attempts = set()
    for source, score, previous in ((original, 60, "—"), (prefix + "print(x + y)\n", 100, "60 / 100점")):
        get("practice-editor-code").fill(source)
        get("practice-editor-run").click()
        expect(get("practice-editor-results")).to_have_text("1 / 1 통과", timeout=30_000)
        get("practice-editor-use").click()
        expect(get("web-submission-preview")).to_have_text(source)
        expect(get("web-submission-send")).to_be_disabled()
        get("web-submission-confirm").check()
        with student.expect_response("**/assignments/" + assignment + "/submissions") as response:
            get("web-submission-send").click()
        assert response.value.status == 202
        receipt = response.value.json()["result"]
        assert not receipt["replayed"] and receipt["submission_id"] not in attempts
        attempts.add(receipt["submission_id"])
        expect(result.locator("dd").first).to_have_text(f"{score} / 100점", timeout=60_000)
        expect(result.locator("dd").nth(1)).to_have_text(previous)
        assert "0012702" not in student.locator("body").inner_text()
        if score == 60:
            result.get_by_role("button", name="평가 항목·수정 힌트 보기").click()
            expect(result).to_contain_text("합이 음수인 경우의 부호를 확인하세요.")
            assert "-10 1" not in result.inner_text() and "print(abs(" not in result.inner_text()
            capture(result, "hint", output)
            if interrupt is not None:
                interrupt()
                get("restore-server-submission").click()
            else:
                result.get_by_text("과제로 돌아가기", exact=True).click()
                expect(get("practice-open")).to_have_text("작성한 코드 이어서 실습")
                get("practice-open").click()
            expect(get("practice-editor-code")).to_have_value(original, timeout=20_000)
    expect(result.get_by_text("+40점", exact=True)).to_be_visible()
    capture(result, "result", output)
    assert student.evaluate("!localStorage.length && !sessionStorage.length")
    return attempts


def verify(web_build, output, *, readiness=False, verification=False, start_flow=False):
    verification |= start_flow
    readiness |= start_flow
    output.mkdir(mode=0o700)
    with first_course_server(web_build, IMAGE) as session, sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True,
            args=[certificate_flag(session.proxy), "--no-proxy-server"]) as browser:
        errors = []

        def isolated():
            ctx = browser.new_context(base_url=session.origin, locale="ko-KR", service_workers="block")
            ctx.set_default_timeout(10_000)
            ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(session.origin + "/")
                      else route.abort())
            ctx.on("weberror", lambda _: errors.append("browser error"))
            return ctx.new_page()

        admin, teacher, student = isolated(), isolated(), isolated()
        base, codes = create_class(admin, session)
        print("PASS · fresh installation, first administrator MFA and new section", flush=True)
        permission_setup(admin, session, base, codes, teacher, output)
        print("PASS · separate instructor with access to the assigned section", flush=True)
        invite = setup_roster(teacher, base, output, omit_first=start_flow)
        print("PASS · roster before activation, course opening and invitation", flush=True)
        enroll(teacher, student, base, invite, output, verification=verification, missing_roster=start_flow)
        print("PASS · invited student registration, opt-in, verification and roster match", flush=True)
        if readiness:
            check_connections(teacher, base, output)
        assignment = publish(teacher, base, output, readiness=readiness)
        if readiness:
            print("PASS · enrollment count and scoped list, Python assignment setup and recheck", flush=True)
        panel = teacher.get_by_test_id("course-start")
        if start_flow:
            expect(panel.locator("li[aria-current=step]")).to_contain_text("공식 제출")
            expect(panel).to_contain_text("접수 0건")
            expect(panel.locator(".primary:visible")).to_have_count(1)
            capture(panel, "first-submit", output)
            panel.get_by_role("link", name="과제 수령 안내 열기").click()
            expect(teacher.locator("#student-handoff")).to_be_visible()
            assert urlsplit(teacher.url).path == base + "/assignments/" + assignment
        exercise(student, invite, assignment, output)
        assert teacher.goto(base).ok
        expect(teacher.get_by_test_id("course-start")).to_contain_text("이용 가능 1명")
        if start_flow:
            expect(panel).to_contain_text("접수 1건")
            expect(panel).not_to_contain_text(NUMBER)
            expect(panel.locator(".primary:visible")).to_have_count(1)
            capture(panel, "latest-submit", output)
            panel.get_by_role("link", name="최근 제출 결과 확인").click()
            assert urlsplit(teacher.url).query == "assignment_id=" + assignment
        else:
            assert teacher.goto(base + "/submissions?assignment_id=" + assignment).ok
        summary = teacher.locator("[data-result-assignment-summary]")
        expect(summary).to_have_attribute("data-assignment-id", assignment)
        expect(summary).to_have_attribute("data-submitted", "1")
        latest = teacher.locator('[data-result-key][data-submitted="yes"]')
        expect(latest).to_have_count(1)
        expect(latest).to_have_attribute("data-publication", "published")
        expect(latest).to_contain_text(NUMBER)
        expect(latest.locator(".result-score-value")).to_have_text("100 / 100점")
        capture(summary, "class", output)
        assert not errors
        print("PASS · Python practice, official submission and grade", flush=True)
    assert not session.paths.root.exists()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions are required.")
    parser = ArgumentParser()
    parser.add_argument("--web", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--readiness", action="store_true", help="Check enrollment filters and the Python readiness panel")
    parser.add_argument("--verification", action="store_true", help="Verify activation counts and filters from the course overview")
    parser.add_argument("--start-flow", action="store_true", help="Repair a missing roster entry and use the first submission actions")
    args = parser.parse_args()
    verify(args.web, args.evidence, readiness=args.readiness, verification=args.verification, start_flow=args.start_flow)
