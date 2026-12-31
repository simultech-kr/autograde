"""Two isolated Chrome sessions for the synthetic Mac IDE and classroom board rehearsal."""
import secrets
from urllib.parse import quote, urlsplit
from weakref import WeakKeyDictionary

from playwright.sync_api import expect

import check_first_course as first


STUDENTS = (first.NUMBER, "0012702")
_seats = WeakKeyDictionary()


def enroll_pair(teacher, students, base, output, *, relogin=False):
    """Keep both student sessions open for independent score and claim checks."""
    a, b = students
    assert len({teacher.context, a.context, b.context}) == 3
    location = urlsplit(teacher.url)
    assert location.scheme == "https" and location.hostname == "127.0.0.1"
    invite = first.setup_roster(teacher, base, output, seats=2, omit_first=False)
    assert urlsplit(invite).netloc == location.netloc
    password = first.enroll(teacher, a, base, invite, output)

    # The single-student walkthrough ends with a one-person count. Enroll
    # the second student without changing the first student's grant or roster.
    assert b.goto(invite).ok
    b.get_by_role("button", name="회원가입", exact=True).click()
    b.locator("input[name=student_key]").fill(STUDENTS[1])
    b.locator("input[name=password]").fill(secrets.token_urlsafe(20))
    b.get_by_role("button", name="가입하고 수업 선택").click()
    card = b.get_by_test_id("linked-enrollment")
    expect(card).to_contain_text(first.TITLE)
    expect(card).to_contain_text("02분반")
    card.get_by_role("button", name="이 수업 수강 신청").click()
    expect(card.locator("[name=token]")).to_be_visible()

    panel = teacher.get_by_test_id("course-start")
    panel.get_by_role("link", name="학생 명단 관리").click()
    teacher.locator(f'a[href*="student_key={STUDENTS[1]}"][href$="#identity-code"]').click()
    code = teacher.locator('form[action$="/registrations/code"]')
    assert code.locator("[name=student_key]").input_value() == STUDENTS[1]
    code.locator("[name=reason]").fill("합성 수강 명단 대조")
    code.locator("[name=confirm]").check()
    code.locator("button").click()
    field = teacher.locator(".registration-complete input[readonly]")
    card.locator("[name=token]").fill(field.input_value())
    card.get_by_role("button", name="계정 활성화").click()
    expect(card).to_have_count(0)
    assert teacher.goto(base).ok
    expect(panel).to_contain_text("이용 가능 2명")
    expect(panel.get_by_test_id("course-connections")).to_contain_text("현재 명단 2명 중 2명 이용 가능")
    for page, number in zip((a, b), STUDENTS):
        assert page.url == invite
        _seats[page] = (location.netloc, base.split("/")[2], number)
    return (invite, password) if relogin else invite


def _request(page, course_key, suffix="", fields=None):
    host, enrolled_course, number = _seats[page]
    location = urlsplit(page.url)
    assert location.scheme == "https" and location.netloc == host and course_key == enrolled_course
    path = "/student/api/course/" + quote(course_key, safe="") + suffix
    # Same-origin fetch keeps the session and local CA checks in Chrome. No
    # cookies, request bodies, response payloads or access codes in test logs.
    payload = page.evaluate("""async ([path, fields]) => {
        const response = await fetch(path, {
            method: fields ? "POST" : "GET", mode: "same-origin", credentials: "same-origin",
            cache: "no-store", redirect: "error", signal: AbortSignal.timeout(20000),
            headers: {Accept: "application/json"},
            ...(fields ? {body: new URLSearchParams(fields)} : {})
        });
        if (!response.ok) throw Error("Student portal HTTP " + response.status);
        return response.json();
    }""", [path, fields])
    assert payload["ok"] is True and payload["result"]["student_key"] == number
    return payload["result"]


def issue(page, course_key, assignment, api_base):
    """Get a fresh single-use claim using this student's session, once per IDE launch."""
    current = _request(page, course_key)
    assert current["course"]["course_key"] == course_key and current["api_base_url"] == api_base
    grant = _request(page, course_key, "/claims", dict(
        assignment_id=assignment, csrf=current["csrf"], request_id=secrets.token_hex(16)))
    claim = grant["claim"]
    assert claim["assignment_id"] == assignment and claim["api_url"] == api_base
    assert claim["code"]
    return claim["code"]


def get_score(page, course_key, assignment):
    """Read only the selected assignment. An empty result is distinct from a published zero."""
    current = _request(page, course_key, "/assignments/" + quote(assignment, safe=""))
    assert current["course"]["course_key"] == course_key and current["assignment_scope"] == assignment
    overview = current["overview"]
    if not overview["latest"]:
        assert not overview["history"]
        return None
    latest, = overview["latest"]
    assert latest["assignment_id"] == assignment
    return latest
