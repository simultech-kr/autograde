"""Open the local faculty index, run the sample and follow the linked teaching steps."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_start as start
finally:
    sys.path.pop(0)


def practice(page):
    page.locator("#probe-run").click()
    expect(page.locator("#check-result")).to_contain_text("6 × 7 = 42", timeout=30000)
    page.locator("#run").click()
    expect(page.locator("#count")).to_have_text("2 / 3 통과", timeout=30000)
    for key, value in (("given", "31"), ("expected", "500"), ("actual", "0")):
        expect(page.locator("#" + key)).to_have_text(value)

    def compare(second):
        page.locator("#compare-fees").click()
        rows = page.locator("#fee-comparison tbody tr")
        expect(rows.first).to_have_text("40분500500일치", timeout=30000)
        expect(rows.last).to_have_text(second, timeout=30000)
        page.get_by_role("button", name="코드로 돌아가기").click()

    compare("41분1000500다름")
    page.locator("#inline-hint").click()
    page.get_by_role("button", name="수정 예시로 다시 실행").click()
    expect(page.locator("#count")).to_have_text("3 / 3 통과", timeout=30000)
    compare("41분10001000일치")


def studio(tab):
    """Follow the index's instructor example without saving or distributing a lesson."""
    tab.locator("#preset").select_option("bicycle")
    tab.locator('[data-step="grading"]').click()
    tab.locator("#bulk-open").click()
    expect(tab.locator("#bulk-context")).to_contain_text("캠퍼스 자전거 대여료 계산하기")
    tab.locator("#bulk-example").click()
    expect(tab.locator("#bulk-input")).to_have_value("51\n71")
    tab.locator("#bulk-run").click()
    expect(tab.locator("#bulk-score")).to_contain_text("100점 → 120점", timeout=30000)
    tab.locator("#bulk-task-fix").click()
    expect(tab.locator("#bulk-outdated")).to_be_hidden()
    tab.locator("#bulk-review").check()
    expect(tab.locator("#bulk-apply")).to_be_enabled()
    tab.locator("#bulk-close").click()
    expect(tab.locator("#bulk-dialog")).to_be_hidden()
    expect(tab.locator("#cases > details")).to_have_count(5)


def verify_sample(ctx, folder, *, editor=start.LINKS["editor"]):
    """Use the two final files from disk in a fresh editor, without a previous review."""
    tab = ctx.new_page()
    tab.goto((folder / editor).as_uri())
    get = tab.locator
    get("#file").set_input_files(folder / start.LINKS["sample-private"])
    expect(get("#saved")).to_contain_text("과제를 열었습니다")
    expect(get("#total")).to_have_text("120점")
    expect(get("#cases details")).to_have_count(7)
    expect(get("#student-verify")).to_be_disabled()
    get("#studio-check").click()
    get("#studio-start").click()
    expect(get("#studio-stop")).to_be_hidden(timeout=85000)
    expect(get("#studio-message")).to_contain_text("모의 채점 통과")
    assert get(".trial-metrics strong").all_text_contents() == ["120점", "0점", "0점"]
    get("#studio-preview").click()
    get("#close").click()
    get("#approve").check()
    for role, state in (("sample-private", "private"), ("sample-public", "verified")):
        with tab.expect_file_chooser() as choice:
            get("#student-verify").click()
        choice.value.set_files(folder / start.LINKS[role])
        expect(get("#student-proof")).to_have_attribute("data-status", state, timeout=20000)
    expect(get("#student-proof")).to_contain_text("학생용 파일 일치")
    tab.close()
    print("PASS · 120-point teacher sample reopened, private ZIP blocked, student file matches")


def feedback(tab):
    """Exercise every scene, including personal history in the newer rehearsal."""
    count = tab.locator("nav a").count()
    assert count in (6, 7)
    expect(tab.locator("img")).to_have_count(count)
    assert tab.evaluate("Array.from(document.images).every(i => i.complete && i.naturalWidth>0)")
    assert tab.evaluate("Array.from(document.links).every(a => a.hash && document.querySelector(a.hash))")
    expect(tab.locator("#p6")).to_contain_text("다시 설명할 학생")
    if count == 7:
        expect(tab.locator("#p7")).to_contain_text("내가 보낸 공통 피드백")
        expect(tab.locator("#p7")).to_contain_text("2명 변화 보기")
    for width in (320, 768, 1366):
        tab.set_viewport_size(dict(width=width, height=820))
        for i in range(1, count + 1):
            tab.locator(f'nav a[href="#p{i}"]').click()
            scene = tab.locator(f"#p{i}")
            scene.locator("summary").click()
            expect(scene.locator("details p")).to_be_visible()
            scene.locator("input").check()
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            scene.locator("input").uncheck()
            scene.locator("summary").click()
            scene.locator("a.contents").click()
    print(f"PASS · {count} teaching cases, expanded captures and disclosures at 320, 768 and 1366 px")


def scores(tab):
    expect(tab.locator("img")).to_have_count(5)
    for width in (320, 768, 1366):
        tab.set_viewport_size({"width": width, "height": 820})
        tab.emulate_media(color_scheme="dark" if width == 320 else "light")
        for panel in ("review", "first", "second", "third", "ledger"):
            tab.locator(f'nav a[href="#{panel}"]').click()
            expect(tab.locator("section:visible")).to_have_count(1)
            expect(tab.locator(f"#{panel}")).to_be_visible()
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            toggle = tab.locator(f"#{panel} figure input")
            toggle.check()
            region = tab.locator(f"#{panel} figure div")
            assert region.locator("img").evaluate("i => i.clientWidth === i.naturalWidth")
            if width == 320:
                assert region.evaluate("e => {e.scrollLeft = 90; return e.scrollLeft > 0}")
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            toggle.uncheck()
        tab.locator("#best").check()
        expect(tab.locator(".choice:visible")).to_contain_text("120 / 120점")
        tab.locator("#latest").check()
        expect(tab.locator(".choice:visible")).to_contain_text("60 / 120점")
    assert tab.evaluate("Array.from(document.images).every(i => i.complete && i.naturalWidth>0)")
    print("PASS · five synthetic portal captures and both grading policies at 320, 768 and 1366 px")


def check(output):
    path = start.build(output, check=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        ctx = browser.new_context(offline=True)
        errors = []
        ctx.on("weberror", lambda err: errors.append(str(err.error)))
        ctx.on("request", lambda req: errors.append(req.url) if req.url.startswith(("http:", "https:")) else None)
        page = ctx.new_page()
        page.goto(path.as_uri())
        for width in (320, 768, 1366):
            page.set_viewport_size({"width": width, "height": 820})
            page.emulate_media(color_scheme="dark" if width == 320 else "light")
            for item in page.locator("details:not([open]) summary").all()[::-1]:
                item.click()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        links = page.locator("a")
        assert links.count() == len(start.LINKS)
        for link in links.all():
            url = unquote(link.get_attribute("href"))
            role, = [key for key, val in start.LINKS.items() if val == url]
            downloads = {"portable": start.LESSON[start.PORTABLE], "toolkit": start.TOOLS[start.TOOLKIT],
                         "faculty-zip": start.LESSON[start.FACULTY],
                         "teaching-tools": start.TEACHING_FILES[start.TEACHING_KIT],
                         "editor-portable": start.LESSON[start.LINKS["editor-portable"]],
                         "sample-public": start.LESSON[start.LINKS["sample-public"]],
                         "sample-private": start.LESSON[start.LINKS["sample-private"]],
                         "verification-tools": start.VERIFIERS[start.VERIFY_KIT]}
            downloads.update({key: start.SERVER_FILES[value.removeprefix(start.STUDIO + "/")]
                              for key, value in start.LINKS.items()
                              if key.startswith("studio-") and value.endswith(".zip")})
            if role in downloads:
                with page.expect_download() as download:
                    link.click()
                assert sha256(download.value.path().read_bytes()).hexdigest() == downloads[role]
                continue
            with ctx.expect_page() as new:
                link.click()
            tab = new.value
            tab.wait_for_load_state("load")
            assert unquote(tab.url).endswith(url.removeprefix("../")), (role, tab.url)
            if role == "practice":
                practice(tab)
            elif role == "faculty":
                expect(tab.locator('a[href="practice.html"]')).to_have_text("모의 제출 시작　→")
                expect(tab.locator("#delivery summary")).to_contain_text("학생용 확인")
            elif role == "scores":
                scores(tab)
            elif role == "editor":
                studio(tab)
            elif role == "feedback":
                expect(tab.locator("nav a")).to_have_count(7)
                feedback(tab)
            elif role == "live":
                expect(tab.locator("#mac")).to_contain_text("내가 보낸 공통 피드백")
                expect(tab.locator("#mac")).to_contain_text("이번 대상 2명 확인")
                expect(tab.locator("#mac")).to_contain_text("Python 수업 시작.command")
                tab.locator("#transfer summary").click()
                expect(tab.locator("#save-tour")).to_have_attribute("href", start.PORTABLE)
                with tab.expect_download() as choice:
                    tab.locator("#save-tour").click()
                assert sha256(choice.value.path().read_bytes()).hexdigest() == start.LESSON[start.PORTABLE]
            elif role in {"faculty-copy", "student-copy"}:
                student = role == "student-copy"
                audience = "student" if student else "instructor"
                expect(tab.locator("#" + audience)).to_have_attribute("aria-pressed", "true")
                name = start.LINKS["sample-public"] if student else start.FACULTY
                tab.locator("#files").set_input_files(path.parent / name)
                tab.locator("#mode").select_option("contents")
                tab.locator("#run").click()
                expect(tab.locator("#result")).to_have_attribute("data-state", "partial")
                expect(tab.locator("#receipt")).to_be_hidden()
                expect(tab.locator("#copy")).to_be_visible(visible=student)
            elif role in {"receive", "receive-office", "studio-receive"}:
                audience = "instructor" if role == "receive" else "institution"
                expect(tab.locator("#" + audience)).to_have_attribute("aria-pressed", "true")
                expect(tab.locator("#mode")).to_have_value("signature")
                names = ([start.PORTABLE] if role == "receive" else
                         [f"{start.COHORT}/{name}" for name in start.CURRENT if name.endswith(".zip")] +
                         [start.LINKS["toolkit"]])
                if role == "studio-receive":
                    names = [start.LINKS[key] for key in ("studio-server", "studio-comparison", "studio-readiness")]
                tab.locator("#files").set_input_files([path.parent / item for item in names])
                tab.locator("#mode").select_option("contents")
                tab.locator("#run").click()
                expect(tab.locator("#result")).to_have_attribute("data-state", "partial")
                expect(tab.locator("#receipt")).to_be_hidden()
            elif role == "backup":
                expect(tab.locator("body")).to_contain_text("check_cohort_restore.py")
            elif role == "studio-restore":
                expect(tab.locator("body")).to_contain_text("check_studio_restore.py")
            elif role in {"ready", "studio-ready"}:
                tab.locator("#preview").click()
                expect(tab.locator("#checks .line")).to_have_count(2)
                expect(tab.locator("#checks")).to_contain_text("CSS HTTP 404")
                tab.locator("#clear").click()
                expect(tab.locator("#report")).to_be_hidden()
            elif role in {"compare", "inspection", "studio-check"}:
                expect(tab.locator("#items li")).to_have_count(32)
            elif "#" in url:
                expect(tab.locator("#" + url.split("#")[1])).to_be_visible()
            else:
                expect(tab.locator("body")).not_to_be_empty()
            tab.close()
        verify_sample(ctx, path.parent)
        assert not errors, errors
        browser.close()
        print(f"PASS · {len(start.LINKS)} links, offline Python 2/3 to 3/3, 40 vs 41, instructor test preview, ZIP integrity")


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    check(parser.parse_args().root.resolve())
