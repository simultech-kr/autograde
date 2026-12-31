"""One synthetic, recoverable engine error in a private HTTPS rehearsal."""
from contextlib import contextmanager
import os
from pathlib import Path
from shlex import quote
import shutil
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

from board_seat_enrollment import STUDENTS, get_score


@contextmanager
def fail_one_execution(private):
    """Only the test process sees this CLI. Never stop a container or the daemon."""
    docker = Path(shutil.which("docker")).resolve(strict=True)
    directory = private / "engine"
    directory.mkdir(mode=0o700)
    entry = directory / "docker"
    arm = directory / "arm"
    # Decline one fixed-stdio run before Docker receives it. Every other
    # operation, including all image checks and the retry, uses real Docker.
    entry.write_text(f"""#!/bin/sh
set -eu
if [ "$1" = run ] && [ "$2" = --rm ] && [ "$3" = --label ]; then
    case "$4" in
        io.autograde.case=*)
            if /bin/rmdir {quote(str(arm))} 2>/dev/null; then exit 125; fi ;;
    esac
fi
exec {quote(str(docker))} "$@"
""")
    entry.chmod(0o700)
    with patch.dict(os.environ, PATH=str(directory) + os.pathsep + os.environ["PATH"]):
        assert Path(shutil.which("docker")) == entry
        yield arm


def recover(session, student, peer, teacher, results, invite, task, arm, history, password):
    from graded_lesson import _zip
    assert len(history) == 3
    grade_url = results.url
    key, = parse_qs(urlsplit(grade_url).query)["course_key"]
    base = f"/courses/{key}/instructor/submissions"
    teacher.close()
    assert student.goto(invite).ok
    get = student.locator(f'article[data-assignment="{task}"]').get_by_test_id
    get("practice-open").click()
    answer = "a, b = map(int, input().split())\nprint(a + b)\n# recovery exercise\n"
    get("practice-editor-code").fill(answer)
    get("practice-editor-run").click()
    expect(get("practice-editor-results")).to_have_text("1 / 1 통과", timeout=30_000)
    get("practice-editor-use").click()
    expect(get("web-submission-preview")).to_have_text(answer)
    get("web-submission-confirm").check()
    submitted = []
    student.on("request", lambda r: submitted.append(1) if r.method == "POST" and
               urlsplit(r.url).path.endswith("/submissions") else None)
    arm.mkdir(mode=0o700)
    with student.expect_response("**/assignments/" + task + "/submissions") as response:
        get("web-submission-send").click()
    assert response.value.status == 202
    ack = response.value.json()["result"]
    sid = ack["submission_id"]
    assert not ack["replayed"] and sid not in history
    banner = student.get_by_test_id("web-submission-receipt")
    expect(banner).to_have_attribute("data-submission-id", sid)
    expect(banner).to_contain_text("채점 중단 · 접수 유지", timeout=45_000)
    expect(banner).to_contain_text("교수자에게 접수번호")
    assert not arm.exists()
    record = session.state.get_bundle_receipt(sid)
    request = session.state.get_bundle_submission(sid)
    assert request.state.value == "infra_failed" and request.failure_code == "sandbox_execution_failed"
    assert record.received_at == ack["received_at"]
    before = get_score(student, key, task)
    assert before["submission_id"] == sid and before["grading_interrupted"] and before["score"] is None
    assert before["version"] == 4 and before["previous_best_score"] == 100
    expect(results.get_by_test_id("grading-interruption")).to_contain_text("최신 제출 1건", timeout=30_000)
    print("PASS fourth submission interrupted, original receipt visible to both roles", flush=True)
    assert get_score(peer, key, task) is None
    context = results.context
    results.close()
    status = []
    student.on("response", lambda response: status.append(response.status) if "/student/api/" in response.url else None)
    with session.offline():
        assert session.state.get_bundle_receipt(sid) == record
    assert session.state.get_bundle_submission(sid) == request
    results = context.new_page()
    results.set_viewport_size({"width": 360, "height": 880})
    results.emulate_media(color_scheme="dark")
    assert results.goto(grade_url).ok
    notice = results.get_by_test_id("grading-interruption")
    expect(notice).to_contain_text("이전 제출 0건")
    assert notice.get_by_role("link").get_attribute("href") == base + "/interrupted"
    row = results.get_by_test_id("result-row").filter(has_text=STUDENTS[0])
    expect(row.get_by_test_id("current-score")).to_contain_text("점수 미확정")
    expect(row.get_by_test_id("previous-best")).to_contain_text("100 / 100점")
    assert all(p.evaluate("document.documentElement.scrollWidth <= innerWidth") for p in (student, results))
    detail = row.get_by_role("link", name="답안·복구 확인").get_attribute("href")
    assert urlsplit(detail).path == base + "/" + sid
    _zip(results, row, sid, answer)
    review = context.new_page()
    assert review.goto(detail).ok
    form = review.locator('form[action$="/' + sid + '/retry"]')
    checkbox = form.locator("input[name=confirm]")
    expect(checkbox).not_to_be_checked()
    assert session.state.get_bundle_submission(sid) == request
    print("PASS server restart, review does not launch a new job, ZIP unchanged", flush=True)
    # The student grant is in memory. A server restart must close access
    # on a shared seat even while the instructor's personal session survives.
    protected = student.get_by_role("button", name="다시 확인", exact=True)
    if not protected.is_visible():
        student.get_by_role("button", name="상태 새로고침", exact=True).click()
    expect(protected).to_be_visible()
    assert 401 in status and not banner.count() and sid not in student.content()
    assert not student.evaluate("localStorage.length || sessionStorage.length")
    expect(student.locator("#main:visible")).to_contain_text("서버가 재시작")
    protected.click()
    login = student.locator('form:has(input[name="student_key"])')
    login.locator("[name=student_key]").fill(STUDENTS[0])
    login.locator("[name=password]").fill(password)
    with student.expect_response("**/student/api/login") as logged:
        login.get_by_role("button", name="로그인", exact=True).click()
    assert logged.value.ok
    # Reenter from the course invitation, without restoring the previous private tab.
    assert student.goto(invite).ok
    expect(student.locator(f'article[data-assignment="{task}"]')).to_be_visible(timeout=20_000)
    later = student.get_by_role("button", name="나중에 선택", exact=True)
    if later.is_visible():
        later.click()
    student.get_by_role("navigation", name="수업 메뉴").get_by_role("link", name="내 점수").click()
    selected = student.locator(f'article[data-score-assignment="{task}"]')
    expect(selected).to_contain_text("채점 중단")
    expect(selected).to_contain_text(sid)
    expect(selected.locator("dd").first).to_have_text("점수 미확정")
    expect(selected.locator("dd").nth(1)).to_have_text("100 / 100점")
    print("PASS expired student session concealed, original receipt found after sign-in", flush=True)
    checkbox.check()
    with review.expect_response("**/" + sid + "/retry") as retried:
        form.get_by_role("button", name="이 접수로 채점 복구").click()
    assert retried.value.status in (302, 303)
    expect(notice).to_have_count(0, timeout=30_000)
    # A fresh view must not rely on the original dashboard's held snapshot.
    assert review.goto(base + "/interrupted").ok
    expect(review.locator("main")).to_contain_text("현재 중단된 채점이 없습니다")
    student.get_by_role("button", name="상태 새로고침", exact=True).click()
    expect(selected.locator("dd").first).to_have_text("100 / 100점", timeout=60_000)
    expect(selected).not_to_contain_text("채점 중단")
    assert results.reload().ok
    expect(row.get_by_test_id("current-score")).to_contain_text("100 / 100점")
    expect(row.get_by_test_id("previous-best")).to_contain_text("100 / 100점")
    expect(results.get_by_test_id("grading-interruption")).to_have_count(0)
    assert session.state.get_bundle_receipt(sid) == record and submitted == [1]
    after = get_score(student, key, task)
    assert after["submission_id"] == sid and after["version"] == 4 and after["score"] == 100
    assert after["previous_best_id"] == history[1] and after["previous_best_score"] == 100
    peer_record, = [row for row in session.state.list_bundle_dashboard_rows(course_key=key, assignment_id=task)
                    if row.student_key == STUDENTS[1]]
    assert not peer_record.submission_count
    with session.state._connection() as db:
        assert db.execute("SELECT count(*) FROM bundle_grading_retries WHERE submission_id=?", (sid,)).fetchone()[0] == 1
    print("PASS original receipt regraded and published, no additional student submission", flush=True)
    return dict(official_after=4, original_score=None, recovered_score=100, previous_best=100, retry_requests=1,
                student_posts=len(submitted), restart=True, same_receipt=True, archive_compared=True,
                narrow_width=360, dark=True, expired_session_blocked=True, relogin=True, peer_submissions=0)
