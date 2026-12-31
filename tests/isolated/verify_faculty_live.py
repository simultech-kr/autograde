"""Exercise the local lecturer rehearsal through its three synthetic Chrome profiles.

Only the disposable two-student classroom is supported. The caller owns the
profiles, their login, and cleanup of all downloads and browser data.
"""
import csv
from io import StringIO
import json
import re
from zipfile import ZipFile

from playwright.sync_api import expect

from python_web_classroom import _grant_browser
from faculty_bicycle import _publish_bicycle


AUTHOR = "990001"
PEER = "990002"
MESSAGE = "31분과 41분의 요금을 확인하세요. 10분이 되지 않는 구간도 과금합니다."


def _handoff(page, url, assignment, *, use_direct_link):
    page.bring_to_front()
    close = page.get_by_role("button", name="나중에 선택하고 닫기")
    page.add_locator_handler(close, lambda: close.click())
    if use_direct_link:
        assert page.goto(url).ok
    else:
        # This is the path in the operator's instructions when the role was
        # opened before publication. No assignment ID has been passed to A.
        assert page.url == url.split("&assignment=", 1)[0]
        assert page.reload().ok
    expect(page.locator(f'article[data-assignment="{assignment}"]')).to_be_visible(timeout=20_000)


def _submit(student, article, endpoint, filename, passed, score, version, kit):
    source = (kit / ("1-60.py" if filename == "partial.py" else "2-100.py")).read_bytes()
    get = student.get_by_test_id
    if version in (1, 2):
        example = kit / ("1-60.py" if version == 1 else "2-100.py")
        assert example.read_bytes() == source
        get("web-submission-open").click()
        get("web-submission-file").set_input_files(example)
        expect(get("web-submission-preview")).to_contain_text("def rental_fee")
    else:
        get("practice-open").click()
        get("practice-editor-code").fill(source.decode())
        get("practice-editor-run").click()
        expect(get("practice-editor-results")).to_have_text(f"{passed} / 3 통과", timeout=30_000)
        get("practice-editor-use").click()
    expect(get("web-submission-send")).to_be_disabled()
    get("web-submission-confirm").check()
    with student.expect_response(endpoint) as receipt:
        get("web-submission-send").click()
    assert receipt.value.status == 202
    sid = receipt.value.json()["result"]["submission_id"]
    expect(article.locator("dd").first).to_have_text(f"{score} / 100점", timeout=60_000)
    expect(article.locator(f'a[href="#history-{sid}"]')).not_to_have_count(0)
    expect(article).to_contain_text(f"버전 {version}")
    return sid, source


def _feedback(teacher, student, row, article, base, first, assignment):
    link = row.get_by_test_id("submission-guidance")
    expect(link).to_have_attribute("href", f"{base}/submissions/{first}?assignment_id={assignment}#submission-guidance")
    link.click()
    panel = teacher.locator("#submission-guidance")
    panel.locator("details:has(textarea) summary").click()
    panel.locator("textarea").fill(MESSAGE)
    panel.locator("form:has(textarea) button[type=submit]").click()
    expect(panel.locator(".guidance-message")).to_have_text(MESSAGE)
    expect(panel.get_by_role("status")).to_contain_text("학생의 확인 응답 없음")
    student.bring_to_front()
    note = article.locator('[data-guidance="current"]')
    expect(note).to_be_visible(timeout=25_000)
    note.locator("[data-guidance-open]").click()
    expect(note.locator("[data-guidance-message]")).to_have_text(MESSAGE)
    with student.expect_response("**/guidance/acknowledge") as confirmed:
        note.locator("[data-guidance-ack]").click()
    assert confirmed.value.status == 200
    expect(note.get_by_role("status")).to_contain_text("교수자에게 확인을 알렸습니다")
    teacher.bring_to_front()
    teacher.reload()
    expect(panel.get_by_role("status")).to_contain_text("학생 확인 ")


def _download(teacher, label):
    with teacher.expect_download() as event:
        teacher.get_by_role("link", name=label, exact=True).click()
    return event.value.path()


def _private_results(student, peer, course, records):
    # Compare an actual owner read to the denial for exactly the same URL.
    # Fetch in Chrome so both requests use the browser's scoped local TLS pin.
    read = """async path => {
        const response = await fetch(path, {cache: "no-store"});
        return [response.status, await response.json()];
    }"""
    for version, ((sid, _), score) in enumerate(zip(records, (60, 100, 60), strict=True), 1):
        path = f"/student/api/course/{course}/submissions/{sid}"
        status, own = student.evaluate(read, path)
        assert status == 200 and own["result"]["student_key"] == AUTHOR
        detail = own["result"]
        assert detail["submission_id"] == sid and detail["result"]["score"] == score
        if version == 1:
            note = detail["instructor_guidance"]
            assert note["message"] == MESSAGE and note["acknowledged_at"]
        else:
            assert "instructor_guidance" not in detail
        status, denied = peer.evaluate(read, path)
        assert status == 404 and denied["error"]["code"] == "result_not_available"
        assert "result" not in denied and MESSAGE not in json.dumps(denied, ensure_ascii=False)


def _export(teacher, policy, expected, version, record):
    teacher.locator("select[name=policy]").select_option(policy)
    teacher.get_by_role("button", name="기준 적용 · 조회").click()
    expect(teacher.locator("select[name=policy]")).to_have_value(policy)
    sheet = _download(teacher, "전체 학생 점수 CSV").read_bytes()
    rows = list(csv.DictReader(StringIO(sheet.decode("utf-8-sig"))))
    assert len(rows) == 2
    grades = {r["학번"]: r for r in rows}
    assert set(grades) == {AUTHOR, PEER}
    with ZipFile(_download(teacher, "전체 학생 제출물 ZIP")) as archive:
        assert archive.read("grades.csv") == sheet
        data = json.loads(archive.read("manifest.json"))
        assert data["policy"] == policy and len(data["students"]) == 2
        task, = data["assignments"]
        assert list(rows[0]) == ["학번", "이름", task["title"], "총점"]
        for column in (task["title"], "총점"):
            assert float(grades[AUTHOR][column]) == expected
            assert grades[PEER][column] == ""
        work = {r["student_key"]: r["cells"] for r in data["students"]}
        entry, = work[AUTHOR]
        missing, = work[PEER]
        assert entry["has_receipt"] and entry["score"] == expected and entry["version"] == version
        assert entry["submission_id"] == record[0]
        name = entry["directory"] + "/main.py"
        assert archive.read(name) == record[1]
        assert [key for key in archive.namelist() if key.endswith("/main.py")] == [name]
        assert missing["state"] == "unsubmitted" and not missing["has_receipt"]
        assert all(missing[key] is None for key in ("score", "submission_id", "directory"))
    return {"points": expected, "version": version, "missing_blank": True, "matched_zip": True}


def verify(control, views, origin, course, admin, folder, scratch, kit):
    """Run publication, three student attempts, feedback, access and export checks."""
    if not __debug__ or not re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", origin):
        raise ValueError("Expected an isolated loopback HTTPS rehearsal with assertions enabled")
    teacher, student, peer = (views[key] for key in ("teacher", "a", "b"))
    assert len({p.context for p in (teacher, student, peer)}) == 3
    base = f"/courses/{course}/instructor"
    teacher.bring_to_front()
    teacher.get_by_role("link", name="이전 과제 가져오기", exact=True).first.click()
    expect(teacher.locator("#assignment-archive")).to_be_attached()
    assignment = _publish_bicycle(teacher, origin + base, course, admin, folder)
    _grant_browser(teacher, scratch)
    url = teacher.locator("[data-handoff-url]").input_value()
    assert url == f"{origin}/app/student?course_key={course}&assignment={assignment}"
    endpoint = f"{origin}/student/api/course/{course}/assignments/{assignment}/submissions"
    results = f"{origin}/app?course_key={course}&assignment_id={assignment}"
    _handoff(student, url, assignment, use_direct_link=False)
    article = student.locator(f'article[data-score-assignment="{assignment}"]')
    row = teacher.get_by_test_id("result-row").filter(has_text=AUTHOR)
    records = []
    for version, (filename, passed, points, previous) in enumerate(
            [("partial.py", 2, 60, None), ("solution.py", 3, 100, 60), ("partial.py", 2, 60, 100)], 1):
        student.bring_to_front()
        if version == 2:
            article.get_by_text("과제로 돌아가기", exact=True).click()
        if version == 3:
            # A perfect score has no "retry" shortcut. Reopen the distributed task.
            assert student.goto(url).ok
        records.append(_submit(student, article, endpoint, filename, passed, points, version, kit))
        if previous:
            expect(article.locator("dd").nth(1)).to_have_text(f"{previous} / 100점")
            expect(article.locator('[data-guidance="current"]')).to_have_count(0)
        teacher.bring_to_front()
        assert teacher.goto(results).ok
        expect(row.get_by_test_id("current-score")).to_contain_text(f"{points} / 100점")
        if previous:
            expect(row.get_by_test_id("previous-best")).to_contain_text(f"{previous} / 100점")
        else:
            _feedback(teacher, student, row, article, base, records[0][0], assignment)
    assert len({record[0] for record in records}) == 3
    control.bring_to_front()
    expect(control.locator("#teacher-score")).to_have_text("제출 1명 · 미제출 1명", timeout=10000)
    expect(control.locator("#a-score")).to_have_text("3차 60점 · 이전 최고 100점")
    expect(control.locator("#b-score")).to_have_text("미제출")
    expect(teacher.get_by_test_id("result-row").filter(has_text=PEER)).to_contain_text("미제출")
    _handoff(peer, url, assignment, use_direct_link=True)
    _private_results(student, peer, course, records)
    teacher.bring_to_front()
    assert teacher.goto(origin + base + "/semester-results").ok
    return dict(scores=[60, 100, 60], previous_best=100, feedback_confirmed=True, peer_denied=3,
                latest=_export(teacher, "latest", 60, 3, records[2]),
                best=_export(teacher, "best", 100, 2, records[1]))
