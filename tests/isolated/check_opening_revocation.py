"""Exercise actual MFA session revocation while a teacher's course start is in flight."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_course_opening import (create_class, expect, institution, permission_setup, review,
                                  sync_playwright, upload, NUMBER)


def verify(folder):
    folder.mkdir(mode=0o700)
    with institution() as session, sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True, args=["--no-proxy-server"]) as browser:
        def context():
            ctx = browser.new_context(locale="ko-KR", base_url=session.origin, service_workers="block")
            ctx.set_default_timeout(12_000)
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(session.origin + "/") else r.abort())
            return ctx

        with context() as left, context() as right:
            owner, teacher = left.new_page(), right.new_page()
            base, codes = create_class(owner, session)
            key = base.split("/")[2]
            permission_setup(owner, session, base, codes, teacher, folder)
            teacher.get_by_test_id("course-start").get_by_role("link", name="수강 명단 등록", exact=True).click()
            upload(teacher, [NUMBER, "0012702"])
            teacher.locator(f'.registration-complete a[href="{base}/settings#course-status"]').click()
            review(teacher)
            grant = owner.locator("#revoke-course form")
            grant.locator("[name=grant]").select_option(index=1)
            grant.locator("[name=current_password]").fill(session.admin_password)
            grant.locator("[name=factor]").fill(next(codes))
            form = teacher.locator("#course-status form")
            form.locator("[name=confirm]").check()

            started, resume = Event(), Event()

            def pending(course):
                assert key == course
                started.set()
                assert resume.wait(20)

            session.courses.before_activate = pending
            with teacher.expect_response(lambda r: r.url == session.origin + base + "/status"
                                         and r.request.method == "POST") as result:
                try:
                    form.locator("button").click(no_wait_after=True)
                    for _ in range(100):
                        if started.is_set():
                            break
                        teacher.wait_for_timeout(40)
                    assert started.is_set()
                    grant.locator("button").click()
                    expect(owner.locator("#revoke-course")).to_contain_text("회수할 담당 분반이 없습니다")
                finally:
                    resume.set()

            status = result.value.status
            course = session.courses.get_course(key)
            assert status == 401 and course["status"] == "preparation"
            assert not any(row["courses"] for row in session.web.identities.list_accounts()
                           if row["username"] == "python_teacher")
            assert owner.goto(base+"/settings").ok
            review(owner)
            teacher.wait_for_load_state("domcontentloaded")
            alert = teacher.get_by_role("alert")
            expect(alert).to_contain_text("이번 요청으로 운영 상태를 변경하지 않았습니다")
            expect(teacher.locator("form")).to_have_count(0)
            expect(teacher.locator("body")).not_to_contain_text("Python 기초 실습")
            assert "set-cookie" not in result.value.headers
            assert result.value.headers["cache-control"] == "no-store"
            teacher.set_viewport_size(dict(width=375, height=810))
            assert teacher.evaluate("document.documentElement.scrollWidth <= innerWidth")
            teacher.locator("main").screenshot(path=folder / "expired-375.png")
            teacher.get_by_role("link", name="교수자 로그인").click()
            expect(teacher).to_have_url(session.origin + "/instructor/login")
            record = dict(passed=True, production_approved=False, synthetic=True, chrome=browser.version,
                          mfa=True, grant_revoked_after_initial_check=True, teacher_response=status, sign_in_link=True,
                          course_status=course["status"], confirmed_by_admin=True)
            (folder / "revoked.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True, help="New results directory")
    if not __debug__:
        parser.error("Assertions are required.")
    os.umask(0o077)
    verify(parser.parse_args().evidence)
    print("PASS · course unchanged after MFA grant revocation, 401 with sign-in action")
