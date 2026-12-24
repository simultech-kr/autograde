"""Offline preflight on the actual three ZIPs, without sharing any of them."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


def run(root: Path, pictures: Path):
    root = root.resolve()
    blocked = []
    manifest = (root/"verification/delivery.json").read_bytes()
    files = {r["audience"]: r for r in json.loads(manifest)["artifacts"]}
    release = files["instructor"]["release"]
    edition, suffix, ubuntu = release.partition("-ubuntu-")
    classroom = edition in ("R10.40", "R10.41", "R10.42")
    pinned_teacher = classroom or edition in ("R10.36", "R10.37", "R10.38", "R10.39")
    lesson_release = "R10.39" if classroom else {"R10.36": "R10.35.2", "R10.37": "R10.35.2"}.get(edition, edition)
    server = edition if pinned_teacher else "R10.35"
    assert lesson_release in ("R10.33", "R10.34", "R10.34.1", "R10.35", "R10.35.1", "R10.35.2", "R10.38", "R10.39")
    if suffix:
        assert not classroom and edition not in ("R10.37", "R10.38", "R10.39")
        assert lesson_release in ("R10.35.1", "R10.35.2") and ubuntu in ("arm64", "amd64")
    package = "Classroom" if classroom else "Demo"
    assert files["instructor"]["name"] == f"Autograde-Python-{package}-{lesson_release}.zip"
    assert all(item["release"] == release for item in files.values())
    if ubuntu or pinned_teacher:
        host = f"ubuntu-{ubuntu}" if ubuntu else "macos-arm64"
        assert files["institution"]["name"] == f"Autograde-Portal-{server}-{host}.zip"
    else:
        assert "-macos-arm64" in files["institution"]["name"]
    widths = [1366, 768, 375, 320]
    with TemporaryDirectory() as tmp, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(offline=True, locale="ko-KR", accept_downloads=True, service_workers="block")
        page.on("pageerror", lambda error: blocked.append(str(error)))
        # The offline teaching file creates a local worker for each run.
        worker_urls = set()
        def inspect_request(req):
            if req.url.startswith(root.as_uri() + "/"):
                return
            if (page.url == (root / "preview/Autograde-Python-Teaching.html").as_uri()
                    and req.resource_type == "script" and req.method == "GET"
                    and re.fullmatch(r"blob:null/[0-9a-f-]{36}", req.url)):
                worker_urls.add(req.url)
                return
            blocked.append("unexpected request")

        page.on("request", inspect_request)
        page.on("websocket", lambda _: blocked.append("socket"))
        page.set_default_timeout(5000)
        get = page.locator

        def fits():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        for width in widths:
            page.set_viewport_size({"width": width, "height": 920 if width > 400 else 820})
            page.emulate_media(color_scheme="dark" if width == 375 else "light")
            if lesson_release in ("R10.34.1", "R10.35", "R10.35.1", "R10.35.2", "R10.38", "R10.39"):
                page.goto((root/"preview/START-HERE.html").as_uri())
                fits()
                if classroom:
                    field = "Autograde-Field-R10.39.html"
                    expect(page.get_by_role("link", name="실습실 점검")).to_have_attribute("href", field)
                    page.get_by_role("link", name="이 PC에서 Python 점검").click()
                    expect(page).to_have_url((root / "preview" / field).as_uri())
                    expect(get("#setup")).to_be_visible()
                    fits()
                    page.go_back()
                if lesson_release in ("R10.35", "R10.35.1", "R10.35.2", "R10.38", "R10.39"):
                    page.get_by_role("link", name="포털 수업 3분 둘러보기").click()
                    expect(page).to_have_url((root/"preview/PORTAL-TOUR.html").as_uri())
                    fits()
                    page.go_back()
                page.get_by_role("link", name="내 수업 과제 만들기").click()
                expect(page).to_have_url((root/"preview/MAKE-LESSON.html").as_uri())
                expect(page.get_by_test_id("lesson-preset").locator("option:enabled")).to_have_count(12)
                expect(page.get_by_test_id("lesson-download")).to_be_disabled()
                if lesson_release in ("R10.35.2", "R10.38", "R10.39"):
                    expect(get("#draft-save")).to_have_count(1)
                    expect(get("#draft-open")).to_have_count(1)
                    expect(get("#draft-password")).to_have_attribute("type", "password")
                if lesson_release in ("R10.35.1", "R10.35.2", "R10.38", "R10.39"):
                    expect(get("#student-export")).to_be_disabled()
                    get("#studio-check").click()
                    expect(get("#studio-start")).to_be_enabled()
                    get("#studio-close").click()
                    page.goto((root/"preview/web-class.html").as_uri())
                    if lesson_release in ("R10.38", "R10.39"):
                        expect(get("body")).to_contain_text("R10.39" if classroom else "R10.38")
                        expect(get("body")).to_contain_text("120건")
                    else:
                        expect(get("body")).to_contain_text("R10.35")
                        expect(get("body")).to_contain_text("40.134초")
                    fits()
                    page.go_back()
                fits()
                if width == 1366:
                    page.screenshot(path=pictures/"lesson.png")
                    page.goto((root/"preview/Autograde-Python-Teaching.html").as_uri())
                    for name, score, previous in ((None, 60, None), ("수정본", 100, 60), ("첫 답안", 60, 100)):
                        if name:
                            get("#choose").click()
                            page.get_by_role("button", name=name, exact=True).click()
                        get("#run").click()
                        expect(get("#stats")).to_contain_text(f"{score} / 100점", timeout=30_000)
                        if previous:
                            expect(get("#stats")).to_contain_text(f"이전 최고 {previous}점")
                    get("#reset").click()
                    page.get_by_role("button", name="초기화", exact=True).click()
                    expect(get("#history")).to_be_empty()
                    expect(get("#stats")).to_be_empty()
                    assert len(worker_urls) == 3
            page.goto((root/"START.html").as_uri())
            expect(get("#student")).to_have_attribute("aria-pressed", "true")
            if pinned_teacher:
                label = "교수자 실습" if classroom else "교수자 시연"
                expect(get("#editions")).to_contain_text(f"서버 {server} · {label} {lesson_release}")
                expect(get("#studio" if edition == "R10.42" else "#editions")).to_contain_text("작업본을 암호화")
            if edition == "R10.42":
                for section in ("campus-cafe", "upgrade"):
                    get(f'#editions a[href="#{section}"]').press("Enter")
                    expect(get("#" + section)).to_be_in_viewport()
                    get(f"#{section} summary").press("Enter")
                    expect(get(f"#{section} details p")).to_be_visible()
                    fits()
                for text in ("캠퍼스 카페 실습 3회", "02 초안 만들기", "직전 제출과 코드 비교", "평가 항목 변화"):
                    expect(get("#campus-cafe")).to_contain_text(text)
                expect(get("#upgrade")).to_contain_text("기존 카페 초안과 제출 기록은 유지")
                get("#campus-cafe").screenshot(path=pictures/f"cafe-{width}.png")
                page.evaluate("window.scrollTo(0,0)")
            else:
                expect(get("#campus-cafe")).to_have_count(0)
            if classroom:
                expect(get("#receipt-recovery")).to_be_visible()
                for text in ("실습 설정 열기", "접수번호", "점수와 이전 최고점 보기", "32 KiB"):
                    expect(get("#receipt-recovery")).to_contain_text(text)
            if edition in ("R10.41", "R10.42"):
                expect(get("#resume-practice")).to_be_visible()
                for text in ("선택한 파일로 실습", "main.py", "제출 전 확인하기", "14건"):
                    expect(get("#resume-practice")).to_contain_text(text)
            else:
                expect(get("#resume-practice")).to_have_count(0)
            if lesson_release in ("R10.38", "R10.39"):
                expect(get("#studio-heading")).to_have_text("포털에서 모의 채점 편집기 받기")
                for text in ("Python 과제 편집기 받기", "MAKE-LESSON.html", "모의 채점 열기 → 세 코드 실행",
                             "학생용 연습 ZIP 받기"):
                    expect(get("#studio")).to_contain_text(text)
                get("#studio details summary").click()
                expect(get("#studio details p")).to_be_visible()
                expect(get("#studio details p")).to_contain_text("교수자용 ZIP 가져오기")
                expect(get("#studio details p")).to_contain_text("비공개 초안")
                fits()
                get("#studio details summary").click()
            else:
                expect(get("#studio")).to_have_count(0)
            if classroom or edition in ("R10.37", "R10.38", "R10.39"):
                expect(get("#upgrade")).to_be_visible()
                prior = {"R10.37": "기존 R10.36은 종료 확인 응답이 없습니다",
                         "R10.38": "R10.37에서 R10.38로 갱신", "R10.39": "R10.38에서 R10.39로 갱신",
                         "R10.40": "R10.39에서 R10.40", "R10.41": "R10.40에서 R10.41로 갱신",
                         "R10.42": "R10.41에서 R10.42로 갱신"}[edition]
                for text in (prior, "portal_shutdown", "clean"):
                    expect(get("#upgrade")).to_contain_text(text)
                if classroom:
                    expect(get("#upgrade")).to_contain_text("logs/portal.log")
                else:
                    get("#upgrade details summary").click()
                    expect(get("#upgrade details p")).to_be_visible()
                    expect(get("#upgrade details p")).to_contain_text("logs/portal.log")
                fits()
                if not classroom:
                    get("#upgrade details summary").click()
                page.evaluate("window.scrollTo(0,0)")
            else:
                expect(get("#upgrade")).to_have_count(0)
            if lesson_release == "R10.39":
                expect(get("#semester")).to_contain_text("점수 CSV, 제출물 ZIP, 대조 도구")
                expect(get("#upgrade")).to_contain_text("check.html")
                assert (root / "preview/Autograde-Semester-Check.html").is_file()
                assert sorted(p.name for p in (root / "student").iterdir()) == [files["student"]["name"]]
            else:
                expect(get("#semester")).to_have_count(0)
            assert not page.evaluate("navigator.onLine")
            fits()
            if width in (375, 1366):
                page.screenshot(path=pictures/f"delivery-{width}.png", full_page=True)
            for role, rec in files.items():
                source = root / role / rec["name"]
                get("#" + role).click()
                if pinned_teacher:
                    versions = {"student": "공개 연습용", "instructor": f"교수자 {lesson_release}", "institution": f"서버 {server}"}
                    expect(get("#release")).to_have_text(versions[role])
                if role == "institution":
                    if ubuntu == "amd64":
                        expect(get("#description")).to_contain_text("Ubuntu 24.04 LTS x86-64 (amd64)")
                        expect(get("#description")).to_contain_text("Linux amd64 채점기")
                        expect(get("#warning")).to_contain_text("uname -m")
                        expect(get("#warning")).to_contain_text("x86_64")
                        expect(get("#warning")).to_contain_text("aarch64")
                    elif ubuntu == "arm64":
                        expect(get("#description")).to_contain_text("Ubuntu 24.04 LTS ARM64")
                        expect(get("#description")).to_contain_text("x86-64")
                    else:
                        expect(get("#description")).to_contain_text("Apple Silicon")
                    if width in (375, 1366):
                        page.screenshot(path=pictures/f"server-{width}.png", full_page=True)
                expect(get("#status")).to_have_attribute("data-state", "idle")
                expect(get("#filename")).to_have_text(source.name)
                assert get("#sha256").text_content() == rec["sha256"]
                if role == "instructor":
                    assert get("#download").get_attribute("href") is None
                    assert get("#download").get_attribute("download") is None
                    assert not get("#confirm").is_checked()
                    expect(get("#warning")).to_contain_text("정답")
                    get("#confirm").check()
                fits()
                assert get("#download").get_attribute("href") == f"{role}/{source.name}"
                if width == 1366:
                    with page.expect_download() as event:
                        get("#download").click()
                    download = event.value
                    assert download.suggested_filename == source.name
                    assert sha256(download.path().read_bytes()).hexdigest() == rec["sha256"]
                    modified = Path(tmp) / source.name
                    raw = bytearray(source.read_bytes())
                    raw[-1] ^= 1
                    modified.write_bytes(raw)
                    get("#file").set_input_files(modified)
                    expect(get("#status")).to_have_attribute("data-state", "error")
                    expect(get("#status")).to_contain_text("다릅니다")
                get("#file").set_input_files(source)
                expect(get("#status")).to_have_attribute("data-state", "success")
                fits()
            get("#instructor").click()
            assert not get("#confirm").is_checked()
            assert get("#download").get_attribute("href") is None
            get("#student").click()
            get("#file").set_input_files(root/"instructor"/files["instructor"]["name"])
            expect(get("#status")).to_have_attribute("data-state", "error")
            get("#preview").click()
            assert page.url == (root / "preview/START-HERE.html").as_uri()
            page.go_back()
            get("#verify").click()
            assert page.url == (root / "verification/VERIFY.html").as_uri() + "#student"
            expect(get("#audience")).to_have_value("student")
            for next_role in ["instructor", "institution", "unknown", "__proto__"]:
                get("#fingerprint").fill("should never be retained")
                page.goto((root / "verification/VERIFY.html").as_uri() + "#" + next_role)
                expect(get("#audience")).to_have_value(next_role if next_role in files else "student")
                if pinned_teacher and next_role in ("instructor", "institution"):
                    expect(get("body")).to_contain_text(files[next_role]["name"])
                if next_role == "institution" and ubuntu:
                    expected = "x86-64 (amd64)" if ubuntu == "amd64" else "ARM64"
                    expect(get("body")).to_contain_text("Ubuntu 24.04 LTS " + expected)
                    expect(get("body")).to_contain_text(files["institution"]["name"])
                    if ubuntu == "amd64":
                        expect(get("body")).to_contain_text("uname -m")
                        expect(get("body")).to_contain_text("x86_64")
                        expect(get("body")).to_contain_text("aarch64")
                        expect(get("body")).to_contain_text("python3 -ISB check-ubuntu.py")
                    fits()
                else:
                    expect(get("body")).not_to_contain_text("check-ubuntu.py")
                expect(get("#fingerprint")).to_have_value("")
            fits()
        assert not blocked, blocked
        browser.close()
        return dict(passed=True, manifest_sha256=sha256(manifest).hexdigest(), chrome=browser.version,
                    widths=widths, downloads=3, same_size_changes_rejected=3, roles=list(files), offline=True,
                    production_approved=False, publisher_verified=False)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Provide a handoff folder and a separate screenshot folder with assertions on")
    handoff = Path(sys.argv[1]).resolve(strict=True)
    images = Path(sys.argv[2]).resolve(strict=True)
    if images.is_relative_to(handoff):
        raise SystemExit("Use a separate screenshot folder")
    print(json.dumps(run(handoff, images)))
