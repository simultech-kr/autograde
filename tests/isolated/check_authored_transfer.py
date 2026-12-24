"""Exercise a reviewed professor ZIP in a disposable Docker classroom using local Chrome."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import runpy
import shutil
from tempfile import TemporaryDirectory
import time
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from autograde import python_lab_browser as lab, python_semester
from autograde.assignment_admin import MAX_ASSIGNMENT_ARCHIVE_BYTES, _read_assignment_archive
from test_python_quick_start import _deliver, _login


ROOT = Path(__file__).resolve().parents[2]


def reviewed_archive(path, reviewed_sha256):
    assert path.is_file() and not path.is_symlink()
    with path.open("rb") as stream:
        raw = stream.read(MAX_ASSIGNMENT_ARCHIVE_BYTES + 1)
    document, roles = _read_assignment_archive(raw)
    assert document["language"] == "python" and document["mode"] == "direct"
    assert document["result_policy"] == "immediate"
    sources = {}
    for role in ("starter", "solution", "negative"):
        with ZipFile(BytesIO(roles[role])) as files:
            sources[role] = files.read("main.py")
    # Only the pinned lesson bank or an explicitly reviewed archive may trigger
    # the instructor's trust checkbox. An editable title does not change code.
    if reviewed_sha256:
        assert sha256(raw).hexdigest() == reviewed_sha256, "Reviewed ZIP changed"
    elif not any(all(item[role + ".py"].encode() == code for role, code in sources.items())
                 for item in python_semester.bank().values()):
        raise ValueError("Review the custom exercise first, then supply --reviewed-sha256")
    cases = [dict(name=t["title"], input=t["input"], output=t["output"])
             for t in document["tests"] if t["public"] is True and t.get("practice") is True]
    assert cases and len(cases) < len(document["tests"]), "Need public examples and graded-only tests"
    starter = sources["starter"].decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    lesson = dict(id="assigned", topic="수업 과제", title=document["title"], task=document["description"],
                  starter=starter, cases=cases)
    return raw, document, sources, lesson


def import_private(page, root, course, admin, raw, document, screens):
    assert page.goto(root + "/assignments/new").ok
    page.get_by_role("link", name="이전 과제 가져오기", exact=True).click()
    form = page.locator('form[action$="/assignments/import"]')
    form.locator("[name=file]").set_input_files(dict(
        name="등록 자료 전체.zip", mimeType="application/zip", buffer=raw))
    form.locator("[name=no_deadline]").check()
    form.get_by_role("button", name="저장 전 확인").click()
    expect(form.locator("[name=review_sha256]")).to_have_value(sha256(raw).hexdigest())
    expect(form.locator("[data-import-summary]")).to_contain_text(document["title"])
    assert not admin.list_drafts(course)
    form.locator("[data-import-check]").screenshot(path=screens / "01-review.png")
    form.get_by_role("button", name="비공개 초안으로 가져오기").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    expect(page.locator("[name=trusted_code]")).not_to_be_checked()
    draft, = admin.list_drafts(course)
    assert draft["visibility"] == "draft" and not draft["published_assignment_id"]
    assert not draft["latest_check"] and not draft["can_publish"]
    for key in ("title", "description", "negative_score", "tests"):
        assert draft[key] == document[key]
    return draft


def validate_then_publish(page, course, admin, draft, screens):
    url = page.url
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        checked = admin.get_draft(course, draft["draft_id"])
        check = checked["latest_check"]
        if check and check["status"] not in {"queued", "running"}:
            break
        page.wait_for_timeout(250)
    else:
        raise TimeoutError("Docker assignment validation")
    assert checked["can_publish"] and checked["visibility"] == "draft"
    assert not checked["published_assignment_id"]
    scores = [c["score"] for c in check["details"]["cases"]]
    assert scores == [draft["max_score"], draft["negative_score"]]
    assert page.goto(url).ok
    publish = page.locator('form[action$="/publish"]')
    expect(publish.locator("[name=confirm]")).not_to_be_checked()
    page.locator("#draft-publish").screenshot(path=screens / "02-private.png")
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    assignment = admin.get_draft(course, draft["draft_id"])["published_assignment_id"]
    assert assignment and assignment == check["assignment_id"]
    return assignment, scores


def _check_bus_case(teacher, detail, test, receipt, result, screens, *, resolved):
    """Follow the same published test through the IDE, projection, cohort filter and code review."""
    criterion, hint = test["evaluation"].strip(), test["hint"].strip()
    private = (test["title"].strip(), test["input"].strip())
    assert criterion and hint and not test["public"] and all(private)
    case = result["rubric"]["case_4"]
    assert case["status"] == ("passed" if resolved else "failed")
    assert criterion in case["feedback"]
    assert (hint in case.get("hint", "")) == (not resolved)
    assert not any(value in json.dumps(case, ensure_ascii=False) for value in private)

    assert teacher.goto(detail).ok
    panel = teacher.locator("#case-insights")
    expect(panel).to_contain_text(criterion)
    for label, count in [("집계 대상", 1), ("최신 제출 만점", int(resolved)), ("재제출로 만점 달성", int(resolved))]:
        expect(panel.locator("dl > div").filter(has_text=label).locator("dd")).to_have_text(f"{count}명")
    status = "실패 → 통과" if resolved else "실패"
    students = panel.get_by_role("link", name=f"테스트 4 {status} 1명 보기", exact=True)
    expect(students).to_be_visible()
    stage = "corrected" if resolved else "first"
    panel.screenshot(path=screens / f"bus-{stage}-insights.png")
    with teacher.expect_popup() as popup:
        panel.get_by_test_id("case-teach").click()
    slide = popup.value
    try:
        expect(slide.get_by_test_id("lesson-topic")).to_have_text(criterion)
        assert slide.url == detail + "/teach/4"
        assert slide.evaluate("window.opener === null && document.referrer === ''")
        for name in ("lesson-input", "lesson-output"):
            expect(slide.get_by_test_id(name)).to_have_count(0)
        reveal = slide.get_by_test_id("lesson-hint")
        expect(reveal.locator("p")).not_to_be_visible()
        reveal.locator("summary").click()
        expect(reveal.locator("p")).to_be_visible()
        expect(reveal.locator("p")).to_have_text(hint)
        html = slide.content()
        assert all(value not in html for value in (*private, "990003", receipt, "bsub_", "최고점"))
        slide.screenshot(path=screens / f"bus-{stage}-teaching.png", full_page=True)
    finally:
        slide.close()

    students.click()
    review = teacher.locator("#case-review")
    expect(review).to_contain_text("최신 공개 결과 기준 · 1명")
    expect(review).to_contain_text("990003")
    review.locator(f'a[href$="/submissions/{receipt}#review-case-4"]').click()
    item = teacher.get_by_test_id("submission-feedback").locator("#review-case-4")
    expect(item).to_be_visible()
    expect(item.locator(".review-message")).to_contain_text(criterion)
    if resolved:
        expect(item.locator(".review-guide")).to_have_count(0)
    else:
        expect(item.locator(".review-guide")).to_contain_text(hint)
    item.screenshot(path=screens / f"bus-{stage}-feedback.png")


def grade(demo, client, assignment, bundles, sources, student, origin, pin, draft, screens, *, bus=None):
    first, wrong = demo["submit"](client, assignment, bundles, sources["negative"])
    if bus:
        _check_bus_case(*bus, first, wrong, screens, resolved=False)
    last, correct = demo["submit"](client, assignment, bundles, sources["solution"])
    assert first != last and wrong["score"] == draft["negative_score"]
    assert correct["score"] == draft["max_score"] > wrong["score"]
    assert correct["previous_best"]["score"] == wrong["score"]
    if bus:
        _check_bus_case(*bus, last, correct, screens, resolved=True)
    _login(student, f"{origin}/courses/{draft['course_key']}/results", pin)
    current = student.locator("#current-" + last)
    expect(current.locator("h3")).to_have_text(draft["title"])
    # The fresh synthetic login opens this prompt after an asynchronous read.
    student.locator("[data-privacy-later]").click()
    expect(student.locator("[data-privacy-prompt]")).to_be_hidden()
    maximum = draft["max_score"]
    previous = f"{wrong['score']:g} / {maximum:g}점"
    expect(current.locator(".portal-score")).to_have_text(f"{maximum:g} / {maximum:g}점")
    prior = current.locator("div").filter(has_text="이전 제출 중 최고점").locator("dd")
    expect(prior).to_have_text(previous)
    expect(student.locator("#history-" + first + " .portal-score")).to_have_text(previous)
    current.screenshot(path=screens / "03-results.png")
    current.get_by_text("채점 상세 보기", exact=True).click()
    assert student.url.endswith("/results/" + last)
    expect(student.locator(".attempt-total")).to_have_text(f"{maximum:g} / {maximum:g}점")
    expect(student.locator(".attempt-change")).to_contain_text(f"+{maximum - wrong['score']:g}점")
    expect(student.locator(".attempt-feedback").first).to_contain_text("충족")
    student.locator("main").screenshot(path=screens / "04-current.png")
    student.set_viewport_size({"width": 375, "height": 812})
    student.emulate_media(color_scheme="dark")
    student.get_by_text("← 이전 버전 1", exact=True).click()
    assert student.url.endswith("/results/" + first)
    expect(student.locator(".attempt-total")).to_have_text(previous)
    expect(student.locator(".attempt-change")).to_have_count(0)
    expect(student.locator(".attempt-feedback").first).to_contain_text("수정 필요")
    if bus:
        test = bus[2]
        opened = student.locator(".attempt-feedback details[open]").filter(has_text=test["evaluation"].strip())
        expect(opened).to_contain_text(test["hint"].strip())
        for field in ("title", "input"):
            assert test[field].strip() not in student.locator("main").text_content()
    assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")
    student.screenshot(path=screens / "05-retry.png", full_page=True)
    student.get_by_text("내 점수 목록", exact=True).click()
    expect(student.locator("#history-" + first)).to_be_in_viewport()
    assert student.url.endswith("/results#history-" + first)
    return dict(first=wrong["score"], final=correct["score"], previous_best=correct["previous_best"]["score"])


def check(args):
    raw, document, sources, lesson = reviewed_archive(args.archive, args.reviewed_sha256)
    template = lab.read_template(args.template, packaged=True)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    screens = args.screens
    screens.mkdir(parents=True, mode=0o700)
    with demo["classroom"](args.image) as session, TemporaryDirectory() as work, sync_playwright() as pw:
        web, api, course, password, pins, admin, bundles = session
        origin = web.public_base_url
        root = origin + f"/courses/{course}/instructor"
        stock = Path(work) / lab.PAGE
        stock.write_bytes(template)
        installed = admin.paths.root / "python-lab" / lab.PAGE
        installed.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(stock, installed)
        with pw.chromium.launch(channel="chrome") as browser:
            teacher = browser.new_page(locale="ko-KR", service_workers="block", http_credentials=dict(
                origin=origin, username="instructor", password=password))
            student = browser.new_page(locale="ko-KR", service_workers="block")
            errors = []
            for page in (teacher, student):
                page.set_default_timeout(12_000)
                page.context.on("weberror", lambda _: errors.append("browser error"))
                page.context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/")
                                   else r.abort())
            draft = import_private(teacher, root, course, admin, raw, document, screens)
            assignment, scores = validate_then_publish(teacher, course, admin, draft, screens)
            detail = root + "/assignments/" + assignment
            link = origin + f"/app/student?course_key={course}&assignment={assignment}"
            pin = pins["990003"]
            # Compares the entire teacher and student HTML, the pinned runtime and
            # the exact public data. Sharing is turned on and back off via the UI.
            code = _deliver(teacher, student, detail, link, pin, lesson, stock, Path(work) / "student.html")
            client = demo["redeem"](api, code, assignment, starter_source=sources["starter"])
            try:
                bus = None
                # Original R10.25 archive had no teaching text. Keep its reproducibility check.
                if (draft["title"] == "통학 버스의 남은 좌석" and sha256(raw).hexdigest() !=
                        "244780a28dd38663f869eaf5ea68ba9f76cc805c6d596ee5f41e2d39d73def18"):
                    bus = teacher, detail, draft["tests"][3]
                results = grade(demo, client, assignment, bundles, sources, student, origin, pin, draft, screens,
                                bus=bus)
                assert not errors
            finally:
                client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    return dict(ok=True, archive_sha256=sha256(raw).hexdigest(), image=args.image,
                private_until_publish=True, validated_scores=scores, public_payload_matches=True,
                tests=len(document["tests"]), practice=len(lesson["cases"]), student=results,
                teaching_case={"index": 4, "failed": 1, "resolved": 1, "hint": True} if bus else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--screens", type=Path, required=True, help="new evidence directory")
    parser.add_argument("--reviewed-sha256", help="required for custom code outside the pinned lesson bank")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    report = json.dumps(check(args), ensure_ascii=False, indent=2)
    (args.screens / "report.json").write_text(report + "\n", encoding="utf-8")
    print(report)
