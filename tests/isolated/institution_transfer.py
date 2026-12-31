"""Optional handoff of the synthetic Mac quick-start exercise into a fresh installation."""
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from playwright.sync_api import expect

from autograde.python_workshop import build_workshop
from python_transfer_source import _check
from test_python_lesson_export import PREVIOUS_COURSE_SHELL, LEGACY_SHELL, PAGE, _expected_course_shell, _unpack_page


def reviewed_sample(path, digest, samples):
    """Never approve or execute a new teacher's unreviewed code in the rehearsal."""
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    archive = Path(path)
    assert not archive.is_symlink() and archive.is_file() and 0 < archive.stat().st_size < 1 << 20
    raw = archive.read_bytes()
    assert sha256(raw).hexdigest() == digest
    fixture = build_workshop("python-addition")
    with ZipFile(BytesIO(raw)) as z:
        assert sum(entry.file_size for entry in z.infolist()) < 1 << 20
        info = json.loads(z.read("download-info.json"))
        assert re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", info["assignment_id"])
        _check(raw, info["assignment_id"], samples)
        assert json.loads(z.read("document.json")) == fixture["document"]
        assert z.read("starter.zip") == fixture["starter"]
    return dict(raw=raw, digest=digest, info=info, doc=fixture["document"], starter=samples["starter"])


def import_review(page, sample, admin, course, screens):
    page.get_by_role("link", name="이전 과제 가져오기", exact=True).click()
    form = page.locator('form[action$="/assignments/import"]')
    due = form.locator("[name=due_at]")
    due.fill("2099-12-20T13:50")
    archive = form.locator("[name=file]")
    check = form.get_by_role("button", name="저장 전 확인")
    save = form.get_by_role("button", name="비공개 초안으로 가져오기")
    summary = form.locator("[data-import-summary]")
    digest = form.locator("[name=review_sha256]")
    posts = []

    def record(request):
        if request.method == "POST":
            posts.append(request.url)

    page.on("request", record)
    target = page.url
    for content, status in [(b"not-a-zip", 400), (sample["raw"], 200)]:
        archive.set_input_files(dict(name="교수자 자료.zip", mimeType="application/zip", buffer=content))
        expect(check).to_be_enabled()
        expect(summary).to_be_hidden()
        expect(digest).to_have_count(0)
        assert posts == ([] if status == 400 else [target])
        with page.expect_response(target) as result:
            check.click()
        assert result.value.status == status and result.value.headers["cache-control"] == "no-store"
        assert not admin.list_drafts(course)
        expect(due).to_have_value("2099-12-20T13:50")
        if status == 400:
            expect(save).to_be_disabled()
            expect(form.locator("[data-import-status]")).to_contain_text("다시 선택")
    expect(digest).to_have_value(sample["digest"])
    for phrase in (sample["doc"]["title"], "Python 3.12", "채점 테스트 2개", "공개 1개 · 비공개 1개",
                   "공개 예제 1개", "100점 만점 · 오답 기대 60점", "채점 즉시 점수와 피드백 공개"):
        expect(summary).to_contain_text(phrase)
    for secret in ("부호 확인", "-10 1", "print(abs(x + y))", "print(x + y)", sample["info"]["draft_id"]):
        assert secret not in result.value.text() and secret not in page.content()
    for width, scheme in ((320, "dark"), (1366, "light")):
        page.set_viewport_size({"width": width, "height": 950})
        page.emulate_media(color_scheme=scheme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert summary.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        if screens:
            form.locator("[data-import-check]").screenshot(path=screens / f"review-{width}.png")
    save.click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    page.remove_listener("request", record)
    assert posts == [target] * 3
    expect(page.locator("[name=trusted_code]")).not_to_be_checked()
    draft, = admin.list_drafts(course)
    assert draft["draft_id"] != sample["info"]["draft_id"] and draft["visibility"] == "draft"
    assert not draft["published_assignment_id"] and not draft["latest_check"] and not draft["can_publish"]
    assert draft["due_at"].startswith("2099-12-20T04:50") and draft["opens_at"] is None
    for key, value in sample["doc"].items():
        if key != "due_at":
            assert draft[key] == value
    print("Mac ZIP · retry, private preview, mobile layout and new schedule verified", flush=True)


def practice(teacher, portal, demo, course, assignment, sample, root):
    """Check both the default denial and the actual student payload after explicit sharing."""
    detail = f"/courses/{course}/instructor/assignments/{assignment}"
    scope = f"/student/api/course/{course}/assignments/{assignment}"
    result = portal.request(scope)["result"]
    item, = result["overview"]["assignments"]
    assert not item.get("practice_zip") and not item["has_submission"] and not item["accepted_at"]
    download = scope + "/practice.zip"
    portal.request(download, form=dict(csrf=result["csrf"]), expected=(404,))
    form, = re.findall(rb'<form [^>]*data-testid="practice-sharing".*?</form>', teacher.request(detail), re.S)
    fields = {key: demo["field"](form, key) for key in ("csrf", "revision", "state")}
    assert fields["state"] == "on"
    teacher.request(detail + "/practice-sharing", form=dict(fields, confirm="yes"), expected=(303,))
    result = portal.request(scope)["result"]
    assert result["overview"]["assignments"][0]["practice_zip"]
    payload = portal.request(download, form=dict(csrf=result["csrf"]))
    assert payload == teacher.request(detail + "/downloads/practice.zip")
    with ZipFile(root / "source/release/Autograde-Python-Lab.zip") as original, ZipFile(BytesIO(payload)) as z:
        assert z.namelist() == [PAGE]
        shell, lessons = _unpack_page(z.read(PAGE))
        assert _unpack_page(original.read(PAGE))[0] == LEGACY_SHELL
        source = root / "source/src/autograde"
        if (source / "workshops/faculty/case_runner.js").is_file():
            assert shell == _expected_course_shell((source / "python_lab_browser.py").read_bytes())
        else:
            assert shell == (PREVIOUS_COURSE_SHELL if (source / "python_faculty.py").is_file() else LEGACY_SHELL)
    doc = sample["doc"]
    assert lessons == [dict(id="assigned", topic="수업 과제", title=doc["title"], task=doc["description"],
                            starter=sample["starter"], cases=[dict(name="기본 덧셈", input="2 3\n", output="5\n")])]
    print("Student practice · denied before sharing, exactly one public case after sharing", flush=True)


def _check_downloads(browser, folder, shots):
    # The rehearsal role only generates synthetic grades. Never reuse its
    # authenticated browser context when opening a downloaded HTML file.
    with browser.new_context(offline=True, locale="ko-KR") as offline:
        test = offline.new_page()
        failed = []
        test.on("pageerror", lambda _: failed.append("script"))
        test.on("request", lambda r: failed.append("network") if r.url.startswith(("http:", "https:")) else None)
        for policy, label in (("latest", "최신 제출"), ("best", "공개 최고점")):
            test.goto((folder / (policy + ".html")).as_uri())
            expect(test.locator("#intro")).to_contain_text("분반 전체 · " + label)
            test.locator("#csv").set_input_files(folder / (policy + ".csv"))
            test.locator("#zip").set_input_files(folder / (policy + ".zip"))
            test.locator("#start").click()
            expect(test.locator("#feedback")).to_have_attribute("data-tone", "ok")
            expect(test.locator("#outcome")).to_contain_text("포털에서 받은 두 원본과 일치")
            expect(test.locator("#students")).to_have_text("1명")
            expect(test.locator("#submissions")).to_have_text("1건")
            if policy == "best":
                expect(test.locator("#version")).to_contain_text("앞선 버전이 1건")
            if shots:
                test.screenshot(path=shots / ("original-" + policy + ".png"), full_page=True)
            other = "best" if policy == "latest" else "latest"
            test.locator("#csv").set_input_files(folder / (other + ".csv"))
            expect(test.locator("#feedback")).to_be_hidden()
            test.locator("#start").click()
            expect(test.locator("#feedback")).to_have_attribute("data-tone", "failed")
            expect(test.locator("#outcome")).to_contain_text("이 점수표는 대조 도구의 기준과 다릅니다")
        assert not failed
    print("Offline Chrome · verified downloaded semester tools for both policies, rejected swapped CSVs", flush=True)


def grade_downloads(page, base, screens, *, checker=False):
    """Follow the visible download controls in addition to checking API responses."""
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as temp:
        folder = Path(temp).resolve() if checker else None
        _grade_downloads(page, base, screens, folder)
        if checker:
            _check_downloads(page.context.browser, folder, screens)


def _grade_downloads(page, base, screens, folder):
    page.set_viewport_size({"width": 1120, "height": 950})
    assert page.goto(base + "/semester-results").ok
    for policy, score in (("latest", 60), ("best", 100)):
        page.locator('select[name=policy]').select_option(policy)
        page.get_by_role("button", name="기준 적용 · 조회").click()
        expect(page.locator('select[name=policy]')).to_have_value(policy)
        if screens:
            page.locator("section").filter(has=page.get_by_role("heading", name="분반 전체 다운로드")).last.screenshot(
                path=screens / "download.png")
        with page.expect_download() as received:
            page.get_by_role("link", name="전체 학생 제출물 ZIP", exact=True).click()
        if folder:
            received.value.save_as(folder / (policy + ".zip"))
            for label, suffix in (("전체 학생 점수 CSV", ".csv"), ("전체 학생 대조 도구", ".html")):
                with page.expect_download() as attachment:
                    page.get_by_role("link", name=label, exact=True).click()
                assert attachment.value.suggested_filename.endswith(suffix)
                attachment.value.save_as(folder / (policy + suffix))
        with ZipFile(received.value.path()) as z:
            row, = csv.DictReader(StringIO(z.read("grades.csv").decode("utf-8-sig")))
            assert float(row["총점"]) == score
            assert json.loads(z.read("manifest.json"))["policy"] == policy
        page.get_by_role("link", name="과제별 점수·제출본", exact=True).click()
        report = page.locator("section").filter(has_text="과제 합계").last
        expect(report).to_contain_text("부호가 있는 두 정수의 합")
        if screens:
            report.screenshot(path=screens / (policy + ".png"))
        page.get_by_role("link", name="분반 학생 목록", exact=True).click()
    print("Chrome · entire class submission downloads matched both grading policies", flush=True)
