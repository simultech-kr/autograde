"""Run the Bus exercise in an isolated, verified Mac classroom with real IDE receipts.

Apple Silicon only. The reviewed Mac ZIP installs inside temporary directories.
A private test adapter targets only its own disposable IDE seat on loopback.
Neither a live course, the desktop clipboard nor an existing IDE profile is used.
"""
import argparse
import csv
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import traceback
from types import SimpleNamespace
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "src"), str(ROOT / "scripts")]

from check_authored_transfer import reviewed_archive
from check_mac_semester_ide import (
    PROFILES, RETRY_CODE, check_home, desktop, launch, practice, require_local_seat, transfer, ui,
)
from check_mac_library_sessions import finish_in_browser, instructor, lesson, require, trial
from mac_term_receipts import _download

CLASS, IDE_HASH, MAC_ZIP = PROFILES[RETRY_CODE]
TITLE = "통학 버스의 남은 좌석"
PINS = {
    "R10.26": ("67593447a06b9259af08a382251a1b00e81b0f0a287a8acadb3877d193a27a29",
               "db500d44bc7459ab3160a2198d41ddc41adc4332b6d7468d1d33621e4771cc2f"),
    "R10.25": ("244780a28dd38663f869eaf5ea68ba9f76cc805c6d596ee5f41e2d39d73def18",
               "594202b53c91f36235e33be75a86b62b3d006518d74418782b8fbf7e08c7fdb8"),
}


def extract_app(source, root):
    # Copy and verify before inspecting or extracting the instructor and IDE bundles.
    require(source.is_file() and source.resolve(strict=True) == source.absolute())
    require(0 < source.stat().st_size < 750 << 20)
    target = root / "class.zip"
    with source.open("rb") as src, target.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    with target.open("rb") as stream:
        import hashlib
        require(hashlib.file_digest(stream, "sha256").hexdigest() == MAC_ZIP)
    subprocess.run(["/usr/bin/ditto", "-x", "-k", target, root], timeout=150, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    target.unlink()
    app = root / "Autograde Class.app"
    # The test runner imports this launcher. Require byte identity with the tested app.
    with ZipFile(app / "Contents/Resources/Teacher.zip") as archive:
        name = "Autograde-Python-Class/teacher/server/scripts/ide/demo-macos-seat.mjs"
        require(archive.namelist().count(name) == 1 and archive.getinfo(name).file_size < 64 << 10)
        require(archive.read(name) == (ROOT / "scripts/ide/demo-macos-seat.mjs").read_bytes())
    return app


def practice_answers(browser, student, digest, root, public, sources):
    package = ui.checked_copy(student, root / "student.zip", digest, 8 << 20)
    with ZipFile(package) as z:
        entry, = z.infolist()
        require(entry.filename == "Autograde-Python-Lab.html" and entry.file_size < 24 << 20)
        html = z.read(entry)
    payload = json.loads(html.split(b'<script type="application/json" id="data">')[1].split(b"</script>")[0])
    require(payload["lessons"] == [public] and len(public["cases"]) == 2)
    lab = root / "lab.html"
    lab.write_bytes(html)
    errors, answers = [], []
    with browser.new_context(offline=True, locale="ko-KR", service_workers="block") as context:
        context.on("request", lambda r: errors.append("request")
                   if r.url != lab.as_uri() and not r.url.startswith(("blob:", "data:")) else None)
        context.on("weberror", lambda _: errors.append("error"))
        page = context.new_page()
        page.goto(lab.as_uri())
        get = page.locator
        expect(get("#title")).to_have_text(TITLE)
        expect(get("#source")).to_have_value(public["starter"])
        for role, filename in (("negative", "main.py"), ("solution", "main (1).py")):
            get("#source").fill(sources[role].decode())
            get("#run").click()
            expect(get("#count")).to_have_text("2 / 2 통과", timeout=25_000)
            expect(get("#feedback")).to_contain_text("공식 제출")
            get("#export").click()
            expect(get("#body")).to_contain_text("공용 PC")
            with page.expect_download() as event:
                get("#modal .solid").click()
            require(event.value.suggested_filename == "main.py")
            dest = root / filename
            event.value.save_as(dest)
            require(dest.read_bytes() == sources[role])
            answers.append(dest)
    require(not errors)
    return answers


def publish(teacher, base, console, raw, doc, screens):
    require(teacher.goto(base + "/assignments/new").ok)
    teacher.get_by_role("link", name="이전 과제 가져오기", exact=True).click()
    form = teacher.locator('form[action$="/assignments/import"]')
    form.locator("[name=file]").set_input_files(dict(
        name="Autograde-Instructor-Bus.zip", mimeType="application/zip", buffer=raw))
    form.locator("[name=no_deadline]").check()
    form.get_by_role("button", name="저장 전 확인").click()
    expect(form.locator("[name=review_sha256]")).to_have_value(sha256(raw).hexdigest())
    expect(form.locator("[data-import-summary]")).to_contain_text(TITLE)
    form.get_by_role("button", name="비공개 초안으로 가져오기").click()
    expect(teacher.locator("[data-draft-revision]")).to_have_text("1")
    expect(teacher.locator("#draft-problem [name=description]")).to_have_value(doc["description"])
    url = teacher.url
    release = teacher.locator('form[action$="/publish"]')
    expect(release).to_be_hidden()
    expect(teacher.locator("[name=trusted_code]")).not_to_be_checked()
    teacher.locator("[name=trusted_code]").check()
    teacher.locator('form[action$="/checks"] button[type=submit]').click()
    deadline = time.monotonic() + 150
    while not release.is_visible() and time.monotonic() < deadline:
        teacher.wait_for_timeout(1200)
        require(teacher.goto(url).ok)
    expect(release.locator("[name=confirm]")).not_to_be_checked()
    teacher.locator("#draft-publish").screenshot(path=screens / "private.png")
    # A verified exercise must not reach the lecturer's live list before explicit publication.
    console.locator("#reloadLessons").click()
    expect(console.locator("#lesson option")).to_have_count(1)
    release.locator("[name=confirm]").check()
    release.locator("button[type=submit]").click()
    expect(teacher.locator("#draft-publish")).to_contain_text("공개 완료")
    console.locator("#reloadLessons").click()
    expect(console.locator("#lesson option")).to_have_count(2)
    choice = console.locator("#lesson option").filter(has_text=TITLE)
    expect(choice).to_have_count(1)
    console.locator("#lesson").select_option(value=choice.get_attribute("value"))
    expect(console.locator("#title")).to_have_text(TITLE)
    expect(console.locator("#submitted")).to_have_text("0")
    console.locator('[data-next="1"]').click()
    expect(console.locator("#claim")).to_be_enabled()


def issue(console):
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


def submit(page, console, doc, points, previous, screens, records, source):
    ui.submit(page)
    modal = page.locator(".monaco-dialog-box:visible")
    expect(modal).to_contain_text("최상위 main.py만 채점합니다.")
    modal.get_by_text("본인 작업물 확인 후 제출", exact=True).click()
    current = f"{points} / 120점"
    before = f"{previous} / 120점" if previous else "공개 기록 없음"
    home = ui.webview(page, "dl.scores div:first-child dd", current, timeout=110)
    expect(home.locator("dl.scores dd")).to_have_text([current, before])
    receipt = home.locator(".result code").text_content()
    require(receipt and re.fullmatch(r"bsub_[A-Za-z0-9_-]+", receipt) and receipt not in [r[0] for r in records])
    detail = ui.webview(page, 'section[aria-label="채점 결과 요약"] p.score', current)
    if previous:
        expect(detail.locator("details.previous-best > summary")).to_contain_text(before)
    failed = detail.locator("details.criterion.needs-work")
    expect(failed).to_have_count(0 if points == 120 else 1)
    hidden = doc["tests"][-1]
    require(not hidden["public"])
    if points < 120:
        text = failed.text_content()
        require(hidden["input"].strip() not in text)
        for key in ("hint", "evaluation"):
            if hidden.get(key):
                require(hidden[key].strip() in text)
        if hidden.get("hint") and not records:
            if not failed.evaluate("node => node.open"):
                failed.locator("summary").click()
            expect(failed).to_contain_text(hidden["hint"], use_inner_text=True)
            expect(failed).to_contain_text(hidden["evaluation"], use_inner_text=True)
            transfer.capture(page, screens, failed, "ide-feedback.png")
    transfer.capture(page, screens, home.locator("dl.scores"), f"ide-score-{len(records)+1}.png")
    # No manual refresh. The server's receipt must reach the presenter, not just the IDE.
    expect(console.locator("#receiptNumber")).to_have_text(receipt, timeout=30_000)
    row = console.locator("#roster tr").last
    expect(row.locator("td").nth(2)).to_have_text(f"{points}점", timeout=30_000)
    expect(row.locator("td").nth(3)).to_have_text(f"{previous}점" if previous else "—")
    records.append((receipt, points, source))


def exercise(browser, seat, env, console, base, answers, sources, doc, screens):
    cache = Path(env["HOME"]) / "Library/Caches/info.cbchoi.autograde.class" / IDE_HASH
    resources = cache / "Autograde IDE.app/Contents/Resources"
    require(resources.resolve(strict=True) == resources)
    manifest = resources / "editor/app/extensions/autograde/package.json"
    require(json.loads(manifest.read_bytes())["version"] == "0.5.38")
    web = "http://" + urlsplit(base).netloc
    api = console.locator("#origin").text_content()
    require(web != api and all(re.fullmatch(r"http://127\.0\.0\.1:\d+", url) and 1024 <= urlsplit(url).port <= 65535
                               for url in (web, api)))
    session = tuple(SimpleNamespace(public_base_url=url) for url in (web, api))
    records = []
    with launch(SimpleNamespace(chromium=browser.browser_type), seat, resources, session) as page:
        require_local_seat(seat, web, api)
        check_home(page, 'button[data-action="manageTrust"]', web, api)
        main, _ = desktop._receive(page, seat, lambda: issue(console), starter_token="seats, people")
        require(main.read_bytes() == sources["starter"])
        for i, (answer, points, previous) in enumerate(
                ((answers[0], 60, None), (answers[1], 120, 60), (answers[0], 60, 120))):
            ui.stage(f"공개 예제 연습본 적용 · 공식 제출 {i+1}차")
            chosen = answer
            if i == 2:
                # A third, distinct source is needed to distinguish newest from highest.
                chosen = answer.parent / "main (2).py"
                chosen.write_bytes(b"# compare last versus best\n" + answer.read_bytes())
            panel = transfer.review(page, chosen, main, title=TITLE)
            transfer.apply(page, panel, main, chosen.read_bytes())
            if i == 0:
                practice(page, {"tests.json": doc})
                expect(console.locator("#submitted")).to_have_text("0")
            submit(page, console, doc, points, previous, screens, records, main.read_bytes())
        require_local_seat(seat, web, api)
        check_home(page, "dl.scores dd", web, api)
    require(not any(seat.iterdir()))
    return records


def exports(teacher, base, console, submissions):
    console.locator('[data-step="2"]').click()
    link = console.locator('[data-link="semester"]').get_attribute("href")
    require(link == base + "/semester-results" and teacher.goto(link).ok)
    cohort = {"990001", "990002", "990003"}
    policies = {}
    for policy, label, version in (("latest", "최신 제출", 3), ("best", "공개 최고점", 2)):
        if policy == "best":
            teacher.locator("#policy").select_option("best")
            with teacher.expect_navigation() as response:
                teacher.get_by_role("button", name="기준 적용 · 조회", exact=True).click()
            require(response.value.ok)
        expect(teacher.locator("#policy option:checked")).to_have_text(label)
        selected, points, source = submissions[version - 1]
        raw = _download(teacher, "전체 학생 점수 CSV")
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        require(len(rows) == 3 and {r["학번"] for r in rows} == cohort)
        with ZipFile(io.BytesIO(_download(teacher, "전체 학생 제출물 ZIP"))) as archive:
            require(archive.read("grades.csv") == raw)
            report = json.loads(archive.read("manifest.json"))
            require(report["policy"] == policy and report["course_key"] == base.split("/")[-2])
            require(len(report["students"]) == 3 and {s["student_key"] for s in report["students"]} == cohort)
            require(all(r["반영 기준"] == label and r["기준 ID"] == report["snapshot_id"] for r in rows))
            learner, = [s for s in report["students"] if s["student_key"] == "990003"]
            cell, = [c for c in learner["cells"] if c["title"] == TITLE]
            require(cell["version"] == version and cell["score"] == points and cell["max_score"] == 120
                    and cell["submission_id"] == selected and cell["latest"]["submission_id"] == submissions[-1][0])
            require(archive.read(cell["directory"] + "/main.py") == source)
            row, = [r for r in rows if r["학번"] == "990003"]
            field = f"{TITLE} [{cell['assignment_key']}] "
            require(float(row[field + "점수"]) == points and float(row[field + "배점"]) == 120
                    and row[field + "제출 ID"] == selected and row[field + "최신 접수 ID"] == submissions[-1][0])
        policies[policy] = dict(version=version, score=points, csv_matches_zip=True, source_matches=True)
    for sid, _, source in submissions:
        require(teacher.goto(base + "/submissions/" + sid).ok)
        with ZipFile(io.BytesIO(_download(teacher, "이 접수의 제출 원본 ZIP 다운로드"))) as archive:
            require(archive.read("main.py") == source)
    return dict(**policies, individual_sources=len(submissions))


def run(args):
    require(__debug__ and sys.platform == "darwin" and platform.machine() == "arm64")
    instructor_pin, student_pin = PINS[args.release]
    raw, doc, sources, public = reviewed_archive(args.instructor, instructor_pin)
    require(doc["title"] == TITLE and doc["negative_score"] == 60 and sum(t["weight"] for t in doc["tests"]) == 120)
    with TemporaryDirectory(dir="/private/tmp", prefix="ag-mac-bus-") as scratch, \
            TemporaryDirectory(dir="/private/tmp", prefix="agui-") as directory:
        root, seat = Path(scratch), Path(directory)
        app = extract_app(args.mac, root)
        with trial(app) as (browser, resources, env, shelf, code):
            require(code == RETRY_CODE)
            ui.stage("오프라인 실습 파일 2개 저장")
            answers = practice_answers(browser, args.student, student_pin, root, public, sources)
            with lesson(browser, resources, env, "signal", first=True, library=False) as (_, console):
                with instructor(console) as (teacher, base):
                    ui.stage("등록 ZIP 비공개 검증 후 교수자 공개")
                    publish(teacher, base, console, raw, doc, args.out)
                    ui.stage("새 좌석에서 IDE 수령 및 시작 코드 확인")
                    records = exercise(browser, seat, env, console, base, answers, sources, doc, args.out)
                    ui.stage("학기 정산 및 각 접수 원본 대조")
                    evidence = exports(teacher, base, console, records)
                    require([p.read_bytes() for p in answers] == [r[2] for r in records[:2]])
                require(finish_in_browser(console) == 200)
            require(not shelf.exists())
    require(not seat.exists() and not root.exists() and not Path(env["HOME"]).exists())
    return dict(ok=True, app=CLASS, app_sha256=MAC_ZIP, ide="0.5.38", cdhash=IDE_HASH, exercise=args.release,
                archive_sha256=instructor_pin, student_sha256=student_pin, synthetic=True, production_approved=False,
                public_passed=[2, 2], maximum=120, scores=[r[1] for r in records], previous=[None, 60, 120],
                public_feedback_checked=all(doc["tests"][-1].get(k) for k in ("hint", "evaluation")),
                receipts_match=True, exports=evidence, seat_clean=True, temporary_home_removed=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--mac", type=Path, required=True)
    parser.add_argument("--instructor", type=Path, required=True)
    parser.add_argument("--student", type=Path, required=True)
    parser.add_argument("--release", choices=PINS, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    args.out.mkdir(mode=0o700)
    try:
        result = run(args)
        with (args.out / "report.json").open("x", encoding="utf-8") as output:
            json.dump(result, output, indent=2, ensure_ascii=False)
            output.write("\n")
        print(json.dumps(result, sort_keys=True))
    except (Exception, desktop.pytest.fail.Exception) as error:
        for frame in traceback.extract_tb(error.__traceback__):
            if Path(frame.filename).resolve().parent == HERE:
                print(Path(frame.filename).name, frame.name, frame.lineno, file=sys.stderr)
        sys.exit(type(error).__name__)
