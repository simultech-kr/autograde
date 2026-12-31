"""Two-tab course opening on disposable loopback HTTP. Requires Chrome, no grader or Next.js."""
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / d) for d in ("src", "tests/integration", "tests/isolated")]

from autograde.instructor_identity import InstructorIdentityStore
from autograde.platform_portal import CoursePortal
from autograde.student_registration import StudentRegistration
from check_first_course import NUMBER, TITLE, capture, create_class, permission_setup
from test_course_portal import serving
from test_instructor_web import setup


@contextmanager
def institution():
    # Use the instructor HTTP fixtures, retaining first-course login, MFA and grants.
    # The full first_course_server needs a local grading image even for portal-only QA.
    with TemporaryDirectory(prefix="course-opening-") as tmp:
        root = Path(tmp)
        browser, state, courses, *_ = setup.__wrapped__(root)
        web = browser.web
        accounts = web.identities = InstructorIdentityStore(root / "accounts.sqlite3", browser_auth=True)
        accounts.initialize()
        password = secrets.token_urlsafe(24)
        accounts.create("owner", "수업 관리자", "admin", password)
        accounts.check_ready()
        portal = CoursePortal({}, b"w" * 32, "http://127.0.0.1", "http://127.0.0.1", instructor=web)
        with serving(portal, None) as server:
            web.web_url = portal.web_url = server.public_base_url
            yield SimpleNamespace(origin=server.public_base_url, admin_user="owner", admin_password=password,
                                  web=web, courses=courses, roster=StudentRegistration(state))


def upload(page, rows, *, replace=False):
    # check_first_course.setup_roster would open the section immediately.
    form = page.locator("#roster-management form")
    form.locator("[name=file]").set_input_files({
        "name": "roster.csv", "mimeType": "text/csv",
        "buffer": ("\ufeff학번\r\n" + "\r\n".join(rows) + "\r\n").encode(),
    })
    form.locator("select[name=mode]").select_option("replace" if replace else "add")
    form.locator("button").click()
    confirm = page.locator('form[action$="/roster/confirm"]')
    confirm.locator("[name=confirm]").check()
    confirm.locator("button").click()
    result = page.locator(".registration-complete")
    expect(result).to_contain_text("추가 1명" if replace else "추가 2명")
    expect(result).to_contain_text("허용 명단 제외 1명" if replace else "허용 명단 제외 0명")


def review(page):
    status = page.locator("#course-status")
    panel = page.get_by_test_id("course-opening-review")
    expect(panel).to_be_visible()
    for text in (TITLE, "2027", "1학기", "02분반", "학번·비밀번호", "등록 2명"):
        expect(panel).to_contain_text(text)
    expect(status.locator("form [name=confirm]")).not_to_be_checked()
    snapshot = status.locator('form input[type=hidden][name=opening_review]').input_value()
    assert snapshot
    return snapshot


def open_section(page, url, expected):
    form = page.locator("#course-status form")
    form.locator("[name=confirm]").check()
    with page.expect_response(lambda r: r.url == url and r.request.method == "POST") as response:
        form.get_by_role("button", name="수업 운영 시작").click()
    assert response.value.status == expected, response.value.status


def exercise(admin, teacher, session, output):
    base, codes = create_class(admin, session)
    key = base.split("/")[2]
    permission_setup(admin, session, base, codes, teacher, output)
    settings = base + "/settings#course-status"
    action = session.origin + base + "/status"
    original = [NUMBER, "0012702"]
    replacement = ["0012702", "0012703"]
    teacher.get_by_test_id("course-start").get_by_role("link", name="수강 명단 등록", exact=True).click()
    upload(teacher, original)
    assert session.roster.eligibility(key) == original
    teacher.locator(f'.registration-complete a[href="{settings}"]').click()
    snapshot = review(teacher)
    capture(teacher.locator("#course-status"), "opening", output)

    # Keep the old tab intact. Replace one ID without changing the displayed count.
    with teacher.context.new_page() as other:
        assert other.goto(base + "/registrations").ok
        upload(other, replacement, replace=True)
    teacher.bring_to_front()
    assert session.roster.eligibility(key) == replacement
    assert review(teacher) == snapshot
    open_section(teacher, action, 409)
    expect(teacher.get_by_role("alert")).to_be_visible()
    assert session.courses.get_course(key)["status"] == "preparation"
    retry = teacher.locator(f'a[href="{settings}"]')
    expect(retry).to_be_visible()
    capture(teacher.locator("main"), "stale", output)

    retry.click()
    expect(teacher).to_have_url(session.origin + settings)
    assert review(teacher) != snapshot
    open_section(teacher, action, 303)
    expect(teacher).to_have_url(session.origin + base)
    start = teacher.get_by_test_id("course-start")
    expect(start).to_contain_text("등록 2명")
    expect(start.locator("[data-course-invitation]")).to_have_count(1)
    assert session.courses.get_course(key)["status"] == "active"
    assert session.roster.eligibility(key) == replacement


def google_exercise(admin, session, output):
    """Compare the two independent institution switches. No external OAuth redirect."""
    from autograde.institution_plugins import InstitutionPlugins
    from test_google_classroom_web import Classroom, CONTENT, STUDENT

    google = session.web.google = Classroom()
    google.active = [dict(id="100", name=TITLE, section="02")]
    policy = session.web.plugins = InstitutionPlugins(session.web.students.state, configured=True,
                                                       default_login=True, default_classroom=True)
    base, _ = create_class(admin, session)
    settings = base + "/settings#course-status"
    action = session.origin + base + "/status"
    admin.get_by_test_id("course-start").get_by_role("link", name="Google 명단·Classroom 연결").click()

    def preview():
        form = admin.locator('form[action$="/google-roster"]')
        form.locator("[name=file]").set_input_files({
            "name": "roster.csv", "mimeType": "text/csv", "buffer": CONTENT,
        })
        form.locator("button").click()
        return admin.locator('form[action$="/google-roster/confirm"]')

    preview()
    expect(admin.locator("main")).to_contain_text("CSV만으로 수강이 승인될 수 있습니다")
    admin.get_by_role("link", name="취소 · 명단으로 돌아가기").click()
    admin.locator("#classroom_id").select_option("100")
    admin.get_by_role("button", name="선택한 수업 확인").click()
    link = admin.locator('form[action$="/google/link"]')
    link.locator("[name=confirm]").check()
    link.locator("button").click()
    admin.get_by_role("link", name="Google 명단 관리 · CSV 등록").click()
    confirm = preview()
    expect(admin.locator("main")).not_to_contain_text("Classroom 미연결")
    confirm.locator("[name=confirm]").check()
    confirm.locator("button").click()
    admin.locator(f'.notice a[href="{settings}"]').click()
    expect(admin).to_have_url(session.origin + settings)
    panel = admin.get_by_test_id("course-opening-review")
    for text in ("등록 2명", "Classroom 일치 1명", "명단 확인 필요 1명", "Google 계정"):
        expect(panel).to_contain_text(text)
    expect(panel).not_to_contain_text(STUDENT)
    capture(admin.locator("#course-status"), "google", output)
    policy.update(google_login=False, classroom=True, revision=policy.flags().revision,
                  actor="admin", reauthorize=lambda: None)
    open_section(admin, action, 409)
    admin.locator(f'a[href="{settings}"]').click()
    expect(panel).to_contain_text("학번·비밀번호")
    expect(panel).to_contain_text("Classroom 일치 1명")
    expect(panel).not_to_contain_text("Google 계정")
    capture(admin.locator("#course-status"), "classroom-only", output)
    open_section(admin, action, 303)
    assert session.courses.get_course(base.split("/")[2])["status"] == "active"


def verify(output, *, google=True):
    output.mkdir(mode=0o700)
    with sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True, args=["--no-proxy-server"]) as browser:
        errors = []

        def isolated(session):
            ctx = browser.new_context(base_url=session.origin, locale="ko-KR", service_workers="block")
            ctx.set_default_timeout(10_000)
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(session.origin + "/") else r.abort())
            ctx.on("weberror", lambda _: errors.append("browser error"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            return ctx

        with institution() as session, isolated(session) as admin, isolated(session) as teacher:
            exercise(admin.new_page(), teacher.new_page(), session, output)
        if google:
            with institution() as session, isolated(session) as admin:
                google_exercise(admin.new_page(), session, output)
            print("PASS · synthetic Classroom match and Google sign-in policy change")
        assert not errors, errors
    print("PASS · same-size roster replacement, stale review 409, fresh confirmation 303 and active section")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions are required.")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True, help="New screenshot directory")
    verify(parser.parse_args().evidence)
