"""Offline learner → verified Mac classroom → actual packaged IDE → official semester exports.

Use a fresh loopback-only class with synthetic data. No school accounts, desktop
clipboard or existing IDE profile are used. Only the disposable test adapter
opens an automation port, never the shipping IDE launcher.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import traceback
from types import SimpleNamespace
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "src"), str(ROOT / "scripts")]

import check_mac_semester_batch as batch
from check_mac_instructor_sessions import (IMPORT_CODE, LOCAL_CODE, LOCAL_RELEASES, RETRY_CODE, REVISION_CODE,
                                           SCHEDULE_CODE, SCHEDULE_RELEASES, require_local_seat)
from check_mac_library_sessions import finish_in_browser, instructor, lesson, require, trial
from autograde import python_semester
import semester_release_payload as media
from verify_mac_python_import import APP_CODE, desktop, launch, ui
import verify_vscode_import as transfer

KEY = batch.TARGET
TITLE = batch.TITLES[KEY]
IMPORT_IDE = "3a6dfd72af1e325d7cbffc60a620609e3b3e460352d8f6687f9308e1061eeb99"
IMPORT_ZIP = "2743e8abad0026ef9fb32e13e1e5b89514ee085c9e072534f424d95ac8f36c3c"
LOCAL_IDE = "7c563c7791f77695d08f9cb1df2be14ce54d92f1a8609a0e00f4a3285acfc5fa"
LOCAL_ZIP = "7a202f87bdfa40a7846aabcb54bcc5c4f42afa8f543c6c992b42735405934f7a"
SCHEDULE_ZIP = "8e741a57ea280ba645b637a4e0380a30f9686394150276d57cee3099ccab7d9a"
PROFILES = {
    media.APP_CODE: ("R10.18", APP_CODE, media.SHA256),
    IMPORT_CODE: ("R10.19", IMPORT_IDE, IMPORT_ZIP),
    LOCAL_CODE: (LOCAL_RELEASES[LOCAL_CODE], LOCAL_IDE, LOCAL_ZIP),
    SCHEDULE_CODE: (LOCAL_RELEASES[SCHEDULE_CODE], LOCAL_IDE, SCHEDULE_ZIP),
    REVISION_CODE: (LOCAL_RELEASES[REVISION_CODE], LOCAL_IDE,
                    "83a5c18567efb5d3257812f545e481d413967884d7a92ae77d231c3d543d7752"),
    RETRY_CODE: (LOCAL_RELEASES[RETRY_CODE], LOCAL_IDE,
                 "0fb08d978218e0131dad85e1980b340b5fcfe02b069374d506f902d15ec86cef"),
}


def downloads(browser, student, root, material):
    """Save real learner downloads. Both the near miss and corrected file pass the two public cases."""
    raw = ui.checked_copy(student, root / "practice.zip", media.STUDENT[KEY], 8 << 20)
    path = root / "lab.html"
    with ZipFile(raw) as archive:
        entry, = archive.infolist()
        require(entry.filename == "Autograde-Python-Lab.html" and entry.file_size <= 24 << 20)
        path.write_bytes(archive.read(entry))
    errors = []
    with browser.new_context(offline=True, locale="ko-KR", service_workers="block") as context:
        context.on("request", lambda r: errors.append(True)
                   if r.url != path.as_uri() and not r.url.startswith(("blob:", "data:")) else None)
        context.on("weberror", lambda _: errors.append(True))
        page = context.new_page()
        page.goto(path.as_uri())
        get = page.locator
        expect(get("#title")).to_have_text(TITLE)
        expect(get("#source")).to_have_value(material["starter.py"])
        answers = []
        for i, name in enumerate(("negative.py", "solution.py")):
            get("#source").fill(material[name])
            get("#run").click()
            expect(get("#count")).to_have_text("2 / 2 통과", timeout=25_000)
            expect(get("#feedback")).to_contain_text("공식 제출")
            get("#export").click()
            expect(get("#body")).to_contain_text("공용 PC")
            with page.expect_download() as event:
                get("#modal .solid").click()
            require(event.value.suggested_filename == "main.py")
            dest = root / ("main (1).py" if i else "main.py")
            event.value.save_as(dest)
            require(dest.read_bytes() == material[name].encode())
            answers.append(dest)
    require(not errors)
    return answers


def issue(console):
    """Only the fixture's mock student code, not printed, logged or sent to the clipboard."""
    console.bring_to_front()
    get = console.locator
    expect(get("#title")).to_have_text(TITLE)
    get("#claim").click()
    expect(get("#fallback")).to_be_visible()
    expect(get("#secret")).to_be_hidden()
    get("#revealSecret").click()
    value = get("#secret").text_content()
    get("#clear").click()
    require(value and not get("#secret").text_content())
    return value


def select_live_assignment(console):
    console.bring_to_front()
    get = console.locator
    get("#reloadLessons").click()
    expect(get("#lesson option")).to_have_count(2)
    option = get("#lesson option").filter(has_text=TITLE)
    expect(option).to_have_count(1)
    get("#lesson").select_option(value=option.get_attribute("value"))
    expect(get("#title")).to_have_text(TITLE)
    expect(get("#submitted")).to_have_text("0")
    get('[data-next="1"]').click()
    expect(get("#launch")).to_be_visible()
    expect(get("#claim")).to_be_enabled()


def practice(page, material):
    page.locator(".tab").filter(has_text="Autograde 학습 홈").first.click()
    desktop._action(page, "button[data-action=localPractice]")
    frame = ui.webview(page, "#practice-example:enabled")
    expect(frame.locator("#practice-example option")).to_have_count(3)
    frame.locator("#practice-example").select_option("0")
    case = material["tests.json"]["tests"][0]
    require(frame.locator("#stdin").input_value() == case["input"])
    frame.locator("#run:enabled").click()
    result = ui.webview(page, '#comparison[data-match="true"]', "예제 일치")
    require(result.locator("#result pre").first.text_content() == case["output"])


def submit(page, console, source, grade, previous, prior_ids, screens):
    ui.submit(page)
    dialog = page.locator(".monaco-dialog-box:visible")
    expect(dialog).to_contain_text("최상위 main.py만 채점합니다.")
    dialog.get_by_text("본인 작업물 확인 후 제출", exact=True).click()
    current = f"{grade} / 100점"
    before = "공개 기록 없음" if not previous else f"{previous} / 100점"
    home = ui.webview(page, "dl.scores div:first-child dd", current, timeout=110)
    expect(home.locator("dl.scores dd")).to_have_text([current, before])
    receipt = home.locator(".result code").text_content()
    require(receipt and receipt not in prior_ids)
    detail = ui.webview(page, 'section[aria-label="채점 결과 요약"] p.score', current)
    if previous:
        expect(detail.locator("details.previous-best > summary")).to_contain_text(before)
    failed = detail.locator("details.criterion.needs-work")
    expect(failed).to_have_count(0 if grade == 100 else 1)
    if grade < 100:
        # The UI has two separate paragraphs, one for feedback and one for the hint.
        expect(failed.locator("p.feedback")).to_have_count(2)
        expect(failed.locator("p.feedback").last).to_contain_text("매장 코드")
    if screens:
        transfer.capture(page, screens, home.locator("dl.scores"), f"score-{len(prior_ids)+1}.png")
    # Observe the actual automatic update in the instructor window. No refresh.
    expect(console.locator("#receiptNumber")).to_have_text(receipt, timeout=30_000)
    expect(console.locator("#roster tr").last.locator("td").nth(2)).to_have_text(f"{grade}점", timeout=30_000)
    expect(console.locator("#roster tr").last.locator("td").nth(3)).to_have_text(
        f"{previous}점" if previous else "—")
    return receipt, grade, source


def wrong_file(page, main, directory, screens):
    """An unrelated main.py must remain a preview, never silently replace the learner's work."""
    folder = directory / "attendance"
    folder.mkdir(mode=0o700)
    wrong = folder / "main.py"
    wrong.write_text(python_semester.lesson("06-attendance")["negative.py"], encoding="utf-8")
    before = main.read_bytes()
    panel = transfer.review(page, wrong, main, title=TITLE, mismatch=True)
    expect(panel.locator("#lesson-warning code")).to_have_text(["summary", "missing_numbers"])
    expect(panel.locator("#apply")).to_have_attribute("aria-describedby", "lesson-warning")
    expect(panel.locator("footer button").first).to_have_text("다른 파일 선택")
    if screens:
        transfer.capture(page, screens, panel.locator("#lesson-warning"), "warning.png")
    panel.locator("#cancel").click()
    expect(page.locator(".tab").filter(has_text="Python 연습 파일 비교")).to_have_count(0)
    require(main.read_bytes() == before)


def check_home(page, marker, web, api):
    # Verify the actual home document. No false positives on an empty/stale webview.
    frame = ui.webview(page, marker)
    expect(frame.locator("#server-address")).to_have_value(api)
    expect(frame.locator("#portal-address")).to_have_value(web)
    expect(frame.locator('#server-discovery, [data-action="discoverServer"]')).to_have_count(0)


def exercise(browser, seat, env, console, base, answers, material, screens, code):
    _, ide_hash, _ = PROFILES[code]
    resources = (Path(env["HOME"]) / "Library/Caches/info.cbchoi.autograde.class" / ide_hash /
                 "Autograde IDE.app/Contents/Resources")
    require(resources.resolve(strict=True) == resources)
    web = "http://" + urlsplit(base).netloc
    api = console.locator("#origin").text_content()
    require(web != api and all(re.fullmatch(r"http://127\.0\.0\.1:\d+", url) and 1024 <= urlsplit(url).port <= 65535
                               for url in (web, api)))
    session = tuple(SimpleNamespace(public_base_url=url) for url in (web, api))
    records = []
    # Use the already verified Mac app installed by this run's Classroom.py.
    # As in verify_mac_python_import, the GUI test attaches only to its own disposable seat.
    with launch(SimpleNamespace(chromium=browser.browser_type), seat, resources, session) as page:
        if code in LOCAL_RELEASES:
            ui.stage("로컬 시연 주소 · 자동 검색 꺼짐 및 신뢰 서버 목록 비어 있음")
            require_local_seat(seat, web, api)
            check_home(page, 'button[data-action="manageTrust"]', web, api)
        main, editor = desktop._receive(page, seat, lambda: issue(console), starter_token="def summary(")
        require(main.read_bytes() == material["starter.py"].encode())
        if code != media.APP_CODE:
            ui.stage("다른 실습 main.py 경고 · 취소 후 기존 코드 유지")
            wrong_file(page, main, answers[0].parent, screens)
        ui.stage("학생용 시작 코드 일치 · 공개 예제를 통과한 두 답안 가져오기")
        for i, answer in enumerate(answers):
            panel = transfer.review(page, answer, main, title=TITLE)
            expect(panel.locator("#lesson-warning")).to_have_count(0)
            transfer.apply(page, panel, main, answer.read_bytes())
            if not i:
                practice(page, material)
                expect(console.locator("#submitted")).to_have_text("0")
            records.append(submit(page, console, main.read_bytes(), 100 if i else 80, 80 if i else None,
                                  [r[0] for r in records], screens))
            ui.stage("제출 결과 일치 · " + str(records[-1][1]))
        # A subsequent regression is necessary to distinguish latest and best selections.
        page.locator(".tab").filter(has_text="main.py").first.click()
        editor.locator(".view-lines").click(position={"x": 35, "y": 20})
        page.keyboard.press("Meta+a")
        regressed = "# ordering experiment\n" + material["negative.py"]
        require(page.evaluate("""text => {
            const clipboardData = new DataTransfer();
            clipboardData.setData("text/plain", text);
            const event = new ClipboardEvent("paste", {clipboardData, bubbles:true, cancelable:true});
            document.activeElement.dispatchEvent(event);
            return event.defaultPrevented;
        }""", regressed))
        page.keyboard.press("Meta+s")
        desktop._until(page, lambda: main.read_text() == regressed, "third source", seconds=10)
        records.append(submit(page, console, main.read_bytes(), 80, 100, [r[0] for r in records], screens))
        if code in LOCAL_RELEASES:
            require_local_seat(seat, web, api)
            check_home(page, "dl.scores dd", web, api)
    require(not any(seat.iterdir()))
    return records


def run(app, student, screens):
    require(__debug__ and sys.platform == "darwin")
    material = python_semester.lesson(KEY)
    with trial(app) as (browser, resources, env, shelf, code), \
            tempfile.TemporaryDirectory(dir="/private/tmp", prefix="agui-") as directory, \
            tempfile.TemporaryDirectory(dir="/private/tmp", prefix="ag-labs-") as work:
        require(code in PROFILES)
        release, _, mac_zip = PROFILES[code]
        if code in LOCAL_RELEASES:
            # The DevTools test adapter imports this file. Confirm that it uses
            # the same launch configuration as the teacher's bundled CLI.
            with ZipFile(resources / "Teacher.zip") as archive:
                name = "Autograde-Python-Class/teacher/server/scripts/ide/demo-macos-seat.mjs"
                require(archive.namelist().count(name) == 1 and archive.getinfo(name).file_size < 64 << 10)
                require(archive.read(name) == (ROOT / "scripts/ide/demo-macos-seat.mjs").read_bytes())
        seat = Path(directory)
        ui.stage("학생 실습 ZIP · 오프라인 공개 예제와 다운로드")
        answers = downloads(browser, student, Path(work), material)
        with lesson(browser, resources, env, "signal", first=True) as (child, console):
            with instructor(console) as (teacher, base):
                ui.stage("교수자 화면에서 실습 10개 등록 · 종합 실습 한 개 검증과 공개")
                ids = batch.create_all(console, teacher, base, child, None, check_blank_dates=code in SCHEDULE_RELEASES)
                batch.publish_restored(teacher, base, child, material, ids)
                select_live_assignment(console)
                ui.stage("새 시연 좌석 · 수령 및 IDE 자동 열기")
                records = exercise(browser, seat, env, console, base, answers, material, screens, code)
                ui.stage("최신 제출과 최고점 정산 원본 대조")
                from mac_term_receipts import verify_exports
                console.locator('[data-step="2"]').click()
                link = console.locator('[data-link="semester"]').get_attribute("href")
                exported = verify_exports(teacher, base, link, material, records)
                require([p.read_bytes() for p in answers] == [r[2] for r in records[:2]])
            require(finish_in_browser(console) == 200)
        batch.verify_library(shelf, check_blank_dates=code in SCHEDULE_RELEASES)
    require(not seat.exists() and not Path(work).exists() and not Path(env["HOME"]).exists())
    return dict(release=release, cdhash=code, mac_zip_sha256=mac_zip,
                wrong_file_cancelled=code != media.APP_CODE, exercise=KEY, synthetic=True,
                production_approved=False, seat_clean=True, temporary_home_removed=True,
                public_passed=[2, 2], scores=[r[1] for r in records], previous=[None, 80, 100],
                receipts_match=True, exports=exported,
                **(dict(discovery_disabled=True, trusted_servers_empty=True, discovery_hidden=True,
                        origins_match=True, demo_launcher_matches=True) if code in LOCAL_RELEASES else {}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("app", type=Path)
    parser.add_argument("student", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--screens", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    if os.path.lexists(args.report) or not args.report.parent.is_dir():
        parser.error("Choose a new report path")
    if args.screens:
        args.screens.mkdir(mode=0o700)
    try:
        result = run(args.app, args.student, args.screens)
        with args.report.open("x", encoding="utf-8") as output:
            json.dump(result, output, indent=2, ensure_ascii=False)
            output.write("\n")
        print(json.dumps(result, sort_keys=True))
    except (Exception, desktop.pytest.fail.Exception) as error:
        for frame in traceback.extract_tb(error.__traceback__):
            if Path(frame.filename).resolve().parent == HERE:
                print(Path(frame.filename).name, frame.name, frame.lineno, file=sys.stderr)
        sys.exit(type(error).__name__)
