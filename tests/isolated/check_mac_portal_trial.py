"""Exercise the prepared Mac app's actual private portals with a synthetic class."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, nullcontext
import csv
from hashlib import sha256
import io
import json
import plistlib
import os
from pathlib import Path
import queue
import re
import shutil
import ssl
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from playwright.sync_api import expect


def check_https(room, source):
    # classroom_https has already loaded the verified deployment probes. Use
    # only this class's ephemeral CA and ports, never a global trust override.
    import deploy
    assert Path(deploy.__file__).resolve() == source / "scripts/deploy/deploy.py"
    tls, = [d for d in room["temporary"] if (d / "ca.pem").is_file()]
    with (tls / "pilot.csv").open(encoding="utf-8", newline="") as config:
        values = dict(csv.reader(config))
    web, api = values["web_public_base_url"], values["public_base_url"]
    assert web == room["origin"] and web != api
    assert all(re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", origin) for origin in (web, api))
    context = ssl.create_default_context(cafile=str(tls / "ca.pem"))
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    # Both listeners expose /readyz. Check the API-only route too, so sending
    # both ports to the student portal cannot pass this test.
    for origin, path, expected in (
        (web, "/readyz", {"status": "ready"}),
        (api, "/readyz", {"status": "ready"}),
        (api, "/v1/healthz", {"status": "ok", "service": "autograde-ide-api", "contract_version": "1"}),
    ):
        status, headers, body = deploy.probe(origin + path, tls_context=context)
        assert status == 200 and headers.get_content_type() == "application/json"
        assert json.loads(body) == expected
    print("Verified classroom HTTPS on web and API /readyz and the separate IDE API route.", flush=True)


def check(root: Path, evidence: Path, *, instructor_samples=False):
    # Only this harness's disposable, fixed three-student class is eligible.
    # Never import a directory of past exports or package a real gradebook.
    samples = {} if instructor_samples else None
    settings = json.loads((root / "Autograde Python.app/Contents/Resources/settings.json").read_bytes())
    portable = "layout" in settings
    if portable:
        # Reproduce the launcher's environment. In particular, no shell
        # configuration, library search overrides or Homebrew PATH entries.
        assert settings["layout"] == "portable-v1"
        keep = ("HOME", "USER", "TMPDIR", "LOGNAME", "LANG", "LC_CTYPE", "__CF_USER_TEXT_ENCODING")
        env = {key: os.environ[key] for key in keep if key in os.environ}
        private = root / ".local/nginx/commands/nginx"
        env["PATH"] = (f"{private.parent}:{root}/.local/bin:/usr/local/bin:"
                       "/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    else:
        env = dict(os.environ, PATH=settings["path"])
    # A normal Mac without the developer tools must not get the system Git
    # install dialog. Limit this check to portal work, not Git-managed content.
    with tempfile.TemporaryDirectory() as scratch:
        tools = Path(scratch).resolve()
        for name in ("git", "python3.12", "python3", "xcode-select"):
            blocker = tools / name
            blocker.write_text('#!/bin/sh\ntouch "$0.called"\nexit 127\n')
            blocker.chmod(0o700)
        env["PATH"] = str(tools) + os.pathsep + env["PATH"]
        with patch.dict(os.environ, env, clear=True):
            if portable:
                assert shutil.which("nginx") == str(private) and private.resolve(strict=True) == private
            report = run_lesson(root, evidence, samples=samples)
        assert not list(tools.glob("*.called")), "Unexpected system developer tool invoked"
    report.update(minimal_launcher_environment=portable, private_nginx=portable,
                  https_web_ready=True, https_api_ready=True, https_ide_api_route=True)
    if samples is not None:
        report["samples_sha256"] = write_samples(evidence, report, samples)
    (evidence / "trial.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified five submissions and both exports with Git and host Python commands unavailable.")


def check_class_counts(guide, expected):
    expect(guide.locator("#class-panel")).to_be_visible()
    expect(guide.locator("#class-tab")).to_have_attribute("aria-selected", "true")
    expect(guide.locator("#practice-panel")).to_be_hidden()
    for metric, count in zip(("submitted", "missing", "perfect", "improved"), expected, strict=True):
        expect(guide.locator("#class-" + metric)).to_have_text(f"{count}명")


def check_server_class(room, *, peer):
    # Independent of the guide's progress and counters. The second student takes
    # three attempts, the first takes exactly two on request, the third none.
    state = room["instructor"].assignments.state
    rows = state.list_bundle_dashboard_rows(course_key=room["course"], assignment_id=room["assignment"])
    assert {r.student_key: r.submission_count for r in rows} == {
        "990001": 2 if peer else 0, "990002": 3, "990003": 0,
    }
    if peer:
        first, = [r for r in rows if r.student_key == "990001"]
        assert first.latest_published_at and first.latest_score == 100
        previous = state.get_bundle_previous_best(first.latest_submission_id)
        assert previous["score"] == 60 and previous["submission_id"] != first.latest_submission_id
        return first.latest_submission_id


def check_class_guide(ui, room, show, teacher, student, evidence):
    guide = ui.guide
    guide.bring_to_front()
    guide.locator("#class-tab").click()
    check_class_counts(guide, (1, 2, 0, 0))
    board = show("board")
    assert len({p.context for p in (guide, teacher, student, board)}) == 4
    assert not board.context.cookies() and board.evaluate("typeof window.trialAction === 'undefined'")
    assert not re.search(r"99000[123]|csrf|submission_id|student_key|instructor_id", board.content(), re.I)
    expect(board.locator("#input")).to_have_value("31")
    board.locator("#prediction").fill("0")
    board.locator("#begin").click()
    for _ in range(3):
        board.locator("#next").click()
    expect(board.locator("#answer")).to_have_text("500")
    expect(board.locator("#feedback")).to_contain_text("몫만 곱하면")
    board.screenshot(path=evidence / "teaching-board.png", full_page=True)
    assert show("board") == board
    expect(board.locator("#prediction")).to_have_value("")
    expect(board.locator("#answer")).to_be_hidden()
    check_server_class(room, peer=False)
    details = show("class-results")
    assert details is not teacher and details.context == teacher.context
    expect(details.locator("#case-insights .ui-metrics dd")).to_have_text(["1명", "0명", "0명"])
    guide.bring_to_front()
    guide.locator("#class-example").click()
    expect(guide.locator("#class-start")).to_be_visible()
    guide.locator("#class-cancel").click()
    expect(guide.locator("#class-start")).to_be_hidden()
    assert ui.step() and ui.display["cohortStage"] == "idle"
    check_server_class(room, peer=False)

    guide.locator("#class-example").click()
    confirmed_token = ui.display["selected"]
    guide.locator("#class-start").click()
    assert ui.step()
    deadline = time.monotonic() + 160
    while ui.display["cohortStage"] != "done":
        assert ui.display["cohortStage"] in ("running", "partial"), ui.display["cohortStage"]
        assert time.monotonic() < deadline, "Peer submission timed out"
        guide.wait_for_timeout(250)
        ui.refresh()
    ui.refresh()
    check_class_counts(guide, (2, 1, 1, 1))
    assert not guide.locator("#class-start:visible:enabled").count()
    # Replaying the confirmation after completion must fail at the bridge even
    # when a delayed duplicate event arrives with the original valid selection.
    assert guide.evaluate("""async token => {
        try { await window.trialAction('class-start', [token, null]); return false; }
        catch { return true; }
    }""", confirmed_token)
    assert ui.step() and ui.display["cohortStage"] == "done"
    peer_id = check_server_class(room, peer=True)
    assert peer_id not in guide.content()
    for width in (320, 375, 768, 1366):
        guide.set_viewport_size(dict(width=width, height=800))
        guide.emulate_media(color_scheme="dark" if width == 375 else "light")
        assert guide.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        guide.screenshot(path=evidence / f"class-{width}.png", full_page=True)

    # A static tab from before the peer submitted would still show one student.
    refreshed = show("class-results")
    assert refreshed.context == teacher.context and refreshed not in (teacher, details)
    assert not teacher.is_closed() and not details.is_closed()
    expect(refreshed.locator("#case-insights")).to_be_in_viewport()
    expect(refreshed.locator("#case-insights .ui-metrics dd")).to_have_text(["2명", "1명", "1명"])
    for control, expected in (("class-submitted", {"990001", "990002"}), ("class-missing", {"990003"})):
        roster = show(control)
        assert roster.context == teacher.context
        listed = roster.get_by_test_id("result-row")
        expect(listed).to_have_count(len(expected), timeout=15000)
        assert set(re.findall(r"99000[1-3]", " ".join(listed.all_text_contents()))) == expected
        assert room["assignment"] in roster.url and room["course"] in roster.url
    current = show("teacher")
    assert current is not teacher and not teacher.is_closed()
    expect(current.locator("#case-insights .ui-metrics dd")).to_have_text(["2명", "1명", "1명"])
    lecture = show("class-lesson")
    assert lecture.context == teacher.context
    assert lecture.url == room["base"] + "/assignments/" + room["assignment"] + "/teach/3"
    assert not re.search(r"99000[1-3]|연습생 [가나다]|bsub_|시연 교수자|최고점|csrf|학생 명단", lecture.content())
    expect(lecture.get_by_test_id("lesson-topic")).to_contain_text("무료 시간을 단 1분")
    expect(lecture.get_by_test_id("lesson-input")).to_have_text("31")
    expect(lecture.get_by_test_id("lesson-output").locator("pre")).not_to_be_visible()
    denied = student.evaluate("async url => (await fetch(url, {redirect:'manual'})).status", lecture.url)
    assert denied in (0, 401, 403, 404)
    guide.bring_to_front()
    guide.locator("#practice-tab").click()
    expect(guide.locator("#class-panel")).to_be_hidden()
    expect(guide.locator("#latest")).to_have_text("60점")
    expect(guide.locator("#best")).to_have_text("100점")
    print("Verified peer grading, fresh class aggregates, both filtered rosters and private teaching view.", flush=True)
    return peer_id


@contextmanager
def hold_grader_for_reentry():
    """Pause only the synthetic second submission, without substituting any grade."""
    from autograde.fixed_stdio_grader import PortalContainerGrader
    started = threading.Event()
    resume = threading.Event()
    original = PortalContainerGrader.grade

    def delayed(grader, **kwargs):
        started.set()
        if not resume.wait(30):
            raise TimeoutError("The student did not reopen results in time")
        return original(grader, **kwargs)

    with patch.object(PortalContainerGrader, "grade", delayed):
        try:
            yield started
        finally:
            resume.set()


def write_samples(evidence, report, samples):
    assert report["passed"] and report["local"] and report["synthetic"] and report["temporary_directories_removed"]
    assert report["all_students_csv_and_sources"]
    verified = {
        "R10.49.8": "9f857c1a409a6b886df3f61277480d832114e8f5e6abc3b1bf95a874d72e35bc",
        "R10.49.7": "3ac8fdbfce29340d87917dec8a0979c0605913c7131be5e3dfad63140e168eb6",
        "R10.48.0": "f500a87912f33296afcca79be431e525ed522528e6d67ff2860c74fea8de36e0",
        "R10.49.2": "82db94f8e4ee2bf45cd28457e9452eb57c549510f361e8d0dfff35a17280f672",
        "R10.49.0": "ea83a11c4f10c1fc6962c6237797398f94074af31e73d306f1dfc38d9a9a3d67",
    }
    release = report["release"].removeprefix("R")
    assert verified[report["release"]] == report["application_sha256"]
    expected = {policy + "/" + file for policy in ("latest", "best")
                for file in ("grades.csv", "submissions.zip", "check.html")}
    assert samples.keys() == expected
    start = Path(__file__).resolve().parents[2] / "scripts/faculty_tryout/semester.html"
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        page = start.read_bytes().replace(b"Autograde 10.48.0", f"Autograde {release}".encode())
        for name, data in sorted({"START.html": page, **samples}.items()):
            info = ZipInfo(name)
            info.external_attr = 0o100600 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    target = evidence / f"Autograde-Semester-{release}-Instructor-Only.zip"
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(stream.getvalue())
    return sha256(stream.getvalue()).hexdigest()


def check_semester_exports(ui, semester, app_version, records, peer_id, *, samples=None):
    """Verify the two policies against the exact, acknowledged answers and two missing/peer states."""
    import trial
    room, downloads = ui.room, ui.downloads
    for policy, points, record in (("latest", 60, records[2]), ("best", 100, records[1])):
        if policy == "best":
            semester.locator('select[name="policy"]').select_option(value="best")
            semester.get_by_role("button", name="기준 적용 · 조회").click()
        names = ("grades.csv", "submissions.zip")
        if samples is not None:
            names += ("check.html",)
        for name in names:
            link = semester.locator(f'a[href*="/{name}?"][href*="scope=all"][href*="policy={policy}"]').first
            with semester.expect_download() as received:
                link.click()
            assert not received.value.failure()
            assert ui.step()
        sheet, = downloads.glob(f"*-{policy}-*.csv")
        archive, = downloads.glob(f"*-{policy}-*.zip")
        grades = list(csv.DictReader(io.StringIO(sheet.read_text(encoding="utf-8-sig"))))
        assert len(grades) == 3
        rows = {r["학번"]: r for r in grades}
        assert set(rows) == {"990001", "990002", "990003"}
        assert float(rows[trial.STUDENT]["총점"]) == points
        assert float(rows["990001"]["총점"]) == 100 and not rows["990003"]["총점"]
        score_only = tuple(map(int, app_version.split("."))) >= (10, 49, 0)
        if not score_only:
            score_col, = [c for c in grades[0] if c.endswith("] 점수")]
            receipt_col, = [c for c in grades[0] if c.endswith("] 제출 ID")]
            status_col, = [c for c in grades[0] if c.endswith("] 상태")]
            assert rows["990003"][status_col] == "미제출"
            assert not rows["990003"][score_col] and not rows["990003"][receipt_col]
        with ZipFile(archive) as z:
            assert z.read("grades.csv") == sheet.read_bytes()
            data = json.loads(z.read("manifest.json"))
            assert data["policy"] == policy and len(data["students"]) == 3
            if score_only:
                assignment, = data["assignments"]
                score_col = assignment["title"]
                assert next(csv.reader(io.StringIO(sheet.read_text(encoding="utf-8-sig")))) == [
                    "학번", "이름", score_col, "총점"]
                assert not rows["990003"][score_col]
            work = {r["student_key"]: r for r in data["students"]}
            assert work.keys() == rows.keys()
            missing, = work["990003"]["cells"]
            assert not missing["has_receipt"] and missing["state"] == "unsubmitted"
            assert all(missing[k] is None for k in ("score", "submission_id", "directory"))
            files = set()
            for key, sid, score, code, version in (
                (trial.STUDENT, record[0], points, record[1], 3 if policy == "latest" else 2),
                ("990001", peer_id, 100, room["samples"]["solution"].encode(), 2),
            ):
                entry, = work[key]["cells"]
                assert entry["has_receipt"] and entry["version"] == version
                assert entry["submission_id"] == sid
                if not score_only:
                    assert rows[key][receipt_col] == sid
                assert entry["score"] == float(rows[key][score_col]) == score
                member = entry["directory"] + "/main.py"
                assert z.read(member) == code
                files.add(member)
            assert len(files) == 2 and files == {n for n in z.namelist() if n.endswith("/main.py")}
            if samples is not None:
                from autograde import semester_check
                assert {n for n in z.namelist() if not n.endswith("/")} == files | {"grades.csv", "manifest.json"}
                csv_bytes, zip_bytes = sheet.read_bytes(), archive.read_bytes()
                expected = semester_check.render(csv_digest="sha256:" + sha256(csv_bytes).hexdigest(),
                    archive_digest="sha256:" + sha256(zip_bytes).hexdigest(), scope="all", policy=policy)
                checker = downloads / ("Autograde-Check-" + sha256(zip_bytes).hexdigest()[:12] + ".html")
                assert checker.read_bytes() == expected
                for name, data in zip(names, (csv_bytes, zip_bytes, expected), strict=True):
                    samples[policy + "/" + name] = data
        print(policy, points, "CSV, ZIP and original code verified", flush=True)


def run_lesson(root: Path, evidence: Path, *, samples=None):
    resources = root / "Autograde Python.app/Contents/Resources"
    app_version = plistlib.loads((resources.parent / "Info.plist").read_bytes())["CFBundleShortVersionString"]
    source = root / ".runtime/Autograde-Institution-Python/source"
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources and resources.parents[2] == root
    trial.verify_source(source)
    trial.verify_web(source)
    trial.check_tools()
    trial.docker_check()
    sys.path[:0] = [str(source / p) for p in ("src", "scripts", "tests/isolated")]
    evidence.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as temp, trial.running_class(source) as room:
        check_https(room, source)
        q = queue.SimpleQueue()
        downloads = Path(temp).resolve() / "trial"
        with trial.windows(room, q, downloads, headless=True) as ui:
            guide = ui.guide
            for width in (320, 375, 768, 1366):
                guide.set_viewport_size(dict(width=width, height=800))
                guide.emulate_media(color_scheme="dark" if width == 375 else "light")
                assert guide.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                guide.screenshot(path=evidence / f"trial-{width}.png", full_page=True)
            expect(guide.locator("#student")).to_be_enabled()
            quick_save = tuple(map(int, app_version.split("."))) >= (10, 49, 2)
            guide.locator("#finish").click()
            if quick_save:
                guide.locator("#save-results").click()
                assert ui.step()
                expect(guide.locator("#settlement-status")).to_contain_text("아직 공식 제출한 답안이 없습니다")
                assert not downloads.exists() or not list(downloads.iterdir())
            guide.locator("#cancel-finish").click()
            expect(guide.locator("#ending")).to_be_hidden()

            def show(role):
                guide.bring_to_front()
                guide.locator("#" + role).click()
                assert ui.step()
                assert role in ui.pages, ui.display["message"]
                return ui.pages[role]

            # Follow the first action in the guide, before any role window exists.
            expect(guide.locator("#sample [data-next]")).to_have_id("partial")
            guide.locator("#partial").click()
            assert ui.step() and not ui.display.get("message"), ui.display.get("message")
            student = ui.pages["student"]
            expect(student.get_by_test_id("practice-editor-code")).to_have_value(room["samples"]["partial"])
            owner = show("teacher")
            assert "자전거" in owner.title()
            assert len({p.context for p in (guide, owner, student)}) == 3
            assert student.evaluate("async () => (await fetch('/instructor/api/v1/bootstrap')).status") in (401, 403)
            assert not ui.profiles["guide"].cookies()
            assert room["status"]() == dict(attempts=0, latest=None, best=None)
            expect(guide.locator("#receipt-actions")).to_be_hidden()
            assert show("student") == student
            get = student.get_by_test_id
            posts = []
            student.on("request", lambda r: posts.append(1) if r.method == "POST" and
                       r.url.endswith("/submissions") else None)
            records = []
            for number, (sample, grade, previous) in enumerate(
                    (("partial", 60, None), ("solution", 100, 60), ("partial", 60, 100)), 1):
                if number > 1:
                    guide.bring_to_front()
                    expect(guide.locator("#sample [data-next]")).to_have_id(sample)
                    guide.locator("#" + sample).click()
                    assert ui.step() and not ui.display.get("message"), ui.display.get("message")
                source_field = get("practice-editor-code")
                expect(source_field).to_be_visible(timeout=22000)
                payload = guide.locator("#" + sample + "-source").input_value()
                suffix = "\n# 세 번째 제출\n" if number == 3 else ""
                assert payload and payload == room["samples"][sample] + suffix
                expect(source_field).to_have_value(payload)
                get("practice-editor-run").click()
                expect(get("practice-editor-results")).to_have_text(
                    ("3" if grade == 100 else "2") + " / 3 통과", timeout=30000)
                get("practice-editor-use").click()
                expect(get("web-submission-preview")).to_have_text(payload)
                send = get("web-submission-send")
                expect(send).to_be_disabled()
                assert len(posts) == number - 1 and room["status"]()["attempts"] == number - 1
                get("web-submission-confirm").check()
                reopen = number == 2 and not app_version.startswith("10.41.")
                with hold_grader_for_reentry() if reopen else nullcontext() as started:
                    with student.expect_response("**/submissions") as accepted:
                        send.click()
                    assert accepted.value.status == 202
                    receipt = accepted.value.json()["result"]
                    assert not receipt["replayed"] and len(posts) == number
                    records.append((receipt["submission_id"], payload.encode()))
                    article = student.locator("article[data-score-assignment]").first
                    if reopen:
                        assert started.wait(8)
                        expect(article).to_be_visible()
                        student.reload()
                        expect(article.get_by_role("status")).to_have_text("채점 중")
                        expect(article.locator("dl dd")).to_have_text(["점수 미확정", "60 / 100점"])
                        expect(student.get_by_text("3초마다 자동 갱신", exact=False)).to_be_visible()
                        assert len(posts) == number
                        article.screenshot(path=evidence / "second-pending.png", animations="disabled")
                        if quick_save:
                            guide.locator("#finish").click()
                            guide.locator("#settlement-policy").select_option("best")
                            guide.locator("#save-results").click()
                            assert ui.step()
                            expect(guide.locator("#settlement-status")).to_contain_text("채점·공개 대기")
                            assert not downloads.exists() or not list(downloads.iterdir())
                            guide.locator("#cancel-finish").click()
                            print("Refused highest-score export while the resubmission is pending", flush=True)
                expect(article.locator("dd").nth(0)).to_have_text(f"{grade} / 100점", timeout=60_000)
                expect(article.locator("dd").nth(1)).to_have_text("—" if previous is None else f"{previous} / 100점")
                if reopen:
                    expect(student.get_by_text("15초마다 자동 갱신", exact=False)).to_be_visible()
                    assert len(posts) == number
                    article.screenshot(path=evidence / "second-published.png", animations="disabled")
                    print("Reopened second grade while running, resumed and displayed 100 with previous 60.", flush=True)
                live = room["status"]()
                assert live == dict(attempts=number, latest=grade, best=max(grade, previous or 0)), live
                ui.last_check = 0
                assert ui.step()
                expect(guide.locator("#latest")).to_have_text(f"{grade}점")
                expect(guide.locator("#best")).to_have_text(f"{live['best']:g}점")
                expect(guide.locator("#review-latest")).to_be_enabled()
                review = show("review-latest")
                assert review.context == owner.context and review.url.endswith("/submissions/" + records[-1][0])
                expect(review.get_by_test_id("submission-feedback")).to_be_visible()
                if number == 1:
                    expect(guide.locator("#review-compare")).to_be_disabled()
                else:
                    if number == 2:
                        expect(guide.locator("#partial")).to_have_text("3차 · 60점 예시로 실습")
                        expect(guide.locator("#sample-note")).to_contain_text("# 세 번째 제출")
                        guide.screenshot(path=evidence / "third-example.png", full_page=True)
                    else:
                        expect(guide.locator("#sample [data-next]")).to_have_count(0)
                        expect(guide.locator("#sample-step")).to_contain_text("직전 제출과 비교")
                        expect(guide.locator("#result-step")).to_contain_text("학기 과제 정산")
                        expect(guide.locator("#send-step")).to_be_hidden()
                    expect(guide.locator("#review-compare")).to_be_enabled()
                    page = show("review-compare")
                    assert page.context == owner.context
                    assert page.url.endswith("/submissions/" + records[-1][0] + "/compare/" + records[-2][0])
                    changes = page.get_by_test_id("submission-case-changes")
                    expect(changes).to_contain_text("새로 통과 2개" if number == 2 else "다시 확인 2개")
                    expect(changes).to_contain_text("계속 통과 3개")
                    expect(changes).to_contain_text("무료 시간을 단 1분 넘겨도")
                    expect(changes.locator("tbody tr")).to_have_count(5)
                    expect(page.locator("pre.source-code")).to_be_visible()
                    if number == 3:
                        expect(page.locator("pre.source-code")).to_contain_text("+# 세 번째 제출")
                        stale = records[0][0]
                        assert stale not in page.url and all(k not in guide.content() for k, _ in records)
                        for w in (1366, 375):
                            page.set_viewport_size(dict(width=w, height=900))
                            page.emulate_media(color_scheme="dark" if w == 375 else "light")
                            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                            page.screenshot(path=evidence / f"comparison-{w}.png", full_page=True)
                            code_panel = page.locator("#compare-files")
                            if w == 1366:
                                left, right = changes.bounding_box(), code_panel.bounding_box()
                                assert left["x"] + left["width"] < right["x"]
                                assert abs(left["y"] - right["y"]) <= 2
                            else:
                                page.locator('a[href="#compare-files"]').click()
                                expect(code_panel).to_be_focused()
                                expect(code_panel).to_be_in_viewport()
                                code_panel.locator('a[href="#compare-head"]').click()
                                expect(page.locator("#compare-head")).to_be_focused()
                        assert student.evaluate("async url => (await fetch(url, {redirect:'manual'})).status", page.url) in (0, 401, 403)
                    print("Verified instructor comparison", number - 1, number, flush=True)
                print("Submission", number, "score", grade, "previous", previous, flush=True)
            guide.screenshot(path=evidence / "scores.png", full_page=True)
            peer_id = check_class_guide(ui, room, show, owner, student, evidence)
            assert len(posts) == 3 and peer_id not in {r[0] for r in records}
            semester = show("semester")
            assert semester.context == owner.context
            check_semester_exports(ui, semester, app_version, records, peer_id, samples=samples)
            # Preserve a hand edit even when a disambiguated exercise was
            # inserted earlier. None of the three submissions used a test fill.
            guide.bring_to_front()
            guide.locator("#partial").click()
            assert ui.step() and not ui.display.get("message"), ui.display.get("message")
            editor = get("practice-editor-code")
            expect(editor).to_have_value(room["samples"]["partial"])
            edited = room["samples"]["partial"] + "\n# 직접 수정한 코드\n"
            editor.fill(edited)
            guide.bring_to_front()
            guide.locator("#solution").click()
            assert ui.step() and "직접 작성" in ui.display["message"]
            assert show("student") == student
            expect(editor).to_have_value(edited)
            assert len(posts) == 3 and room["status"]()["attempts"] == 3
            student.close()
            ui.profiles["student"].clear_cookies()
            expect(show("student").get_by_test_id("practice-open")).to_be_visible()
            guide.reload()
            assert ui.step()
            expect(guide.locator("#latest")).to_have_text("60점")
            previous = ui.browser
            old_profiles = set(ui.profiles.values())
            selected = ui.display["selected"]
            backups = {p.name: sha256(p.read_bytes()).digest() for p in downloads.iterdir()}
            assert len(backups) == (4 if samples is None else 6)
            previous.close()
        ui.detach()
        with trial.windows(room, q, downloads, headless=True, session=ui) as ui:
            guide = ui.guide
            assert ui.browser != previous and not previous.is_connected()
            assert ui.display["selected"] == selected and ui.display["attempts"] == 3
            expect(guide.locator("#sample [data-next]")).to_have_count(0)
            expect(guide.locator("#sample-step")).to_contain_text("직전 제출과 비교")
            expect(guide.locator("#latest")).to_have_text("60점")
            expect(guide.locator("#best")).to_have_text("100점")
            assert room["status"]() == dict(attempts=3, latest=60, best=100)
            assert ui.display["cohortStage"] == "done"
            guide.locator("#class-tab").click()
            check_class_counts(guide, (2, 1, 1, 1))
            assert not guide.locator("#class-start:visible:enabled").count()
            assert check_server_class(room, peer=True) == peer_id
            guide.locator("#practice-tab").click()
            current = show("student")
            expect(current.get_by_test_id("practice-open")).to_be_visible()
            assert current.evaluate("async () => (await fetch('/instructor/api/v1/bootstrap')).status") in (401, 403)
            assert "자전거" in show("teacher").title()
            resumed = show("review-compare")
            assert resumed.context == ui.profiles["teacher"]
            assert resumed.url.endswith("/submissions/" + records[2][0] + "/compare/" + records[1][0])
            expect(resumed.get_by_test_id("submission-case-changes")).to_contain_text("다시 확인 2개")
            assert len(set(ui.profiles.values()) - old_profiles) == 3 and not ui.profiles["guide"].cookies()
            overview, _ = ui.catalog(reconnect=False)
            assert overview["latest"][0]["submission_id"] == records[-1][0]
            assert {p.name: sha256(p.read_bytes()).digest() for p in downloads.iterdir()} == backups
            guide.locator("#finish").click()
            if quick_save:
                from autograde import semester_check
                for policy, label, points, index in (("latest", "최신 제출", 60, 2), ("best", "공개 최고점", 100, 1)):
                    guide.locator("#settlement-policy").select_option(policy)
                    guide.locator("#save-results").click()
                    expect(guide.locator("#confirm-finish")).to_be_disabled()
                    assert ui.step()
                    expect(guide.locator("#settlement-status")).to_contain_text(label + " 저장 완료")
                    expect(guide.locator("#confirm-finish")).to_be_enabled()
                    folder, = downloads.glob("Autograde-" + policy + "-*")
                    assert folder.is_dir() and not folder.stat().st_mode & 0o077
                    assert {p.name for p in folder.iterdir()} == {"grades.csv", "submissions.zip", "check.html"}
                    csv_bytes = (folder / "grades.csv").read_bytes()
                    zip_bytes = (folder / "submissions.zip").read_bytes()
                    assert csv_bytes == next(downloads.glob(f"*-{policy}-*.csv")).read_bytes()
                    with ZipFile(io.BytesIO(zip_bytes)) as archive:
                        assert archive.read("grades.csv") == csv_bytes
                        report = json.loads(archive.read("manifest.json"))
                        owner, = [s for s in report["students"] if s["student_key"] == trial.STUDENT]
                        cell, = owner["cells"]
                        assert report["policy"] == policy and cell["score"] == points
                        assert cell["submission_id"] == records[index][0]
                        assert archive.read(cell["directory"] + "/main.py") == records[index][1]
                    assert (folder / "check.html").read_bytes() == semester_check.render(
                        csv_digest="sha256:" + sha256(csv_bytes).hexdigest(),
                        archive_digest="sha256:" + sha256(zip_bytes).hexdigest(), scope="all", policy=policy)
                    for width in (320, 375, 768, 1366):
                        guide.set_viewport_size(dict(width=width, height=880))
                        guide.emulate_media(color_scheme="dark" if width == 375 else "light")
                        assert guide.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                        if policy == "best":
                            guide.locator("#ending").screenshot(path=evidence / f"results-{width}.png")
                print("Verified both one-click exit exports, student source, score and checker", flush=True)
            guide.locator("#confirm-finish").click()
            assert not ui.step()
    assert all(not p.exists() for p in room["temporary"])
    report = dict(passed=True, release="R" + app_version, synthetic=True, local=True, production_approved=False,
                  reentry_during_grading=not app_version.startswith("10.41."),
                  application_sha256=sha256((resources / "trial.py").read_bytes()).hexdigest(),
                  verified_exit_bundle=quick_save, pending_export_blocked=quick_save,
                  guide_sha256=sha256((resources / "guide.html").read_bytes()).hexdigest(),
                  board_sha256=sha256((resources / "teaching_board.html").read_bytes()).hexdigest(),
                  teaching_board_isolated=True, teaching_board_reset=True,
                  scores=[60, 100, 60], distinct_submissions=len(set(r[0] for r in records)),
                  guided_third_example=True, unsaved_answer_preserved=True,
                  peer_scores=[60, 100], cohort_submissions=5, class_submitted=2, class_missing=1,
                  class_improved=1, peer_recovery_verified=True, classroom_lesson_private=True,
                  refreshed_insights=True, filtered_rosters_verified=True, all_students_csv_and_sources=True,
                  exports=["latest", "best"], scores_after_recovery=True, recovery_with_fresh_profiles=True,
                  comparison_after_recovery=True, instructor_only=True, compared_cases=5, transitions=[2, -2],
                  no_duplicate_submission_or_export=True, temporary_directories_removed=True)
    print("Verified three independent contexts, refresh, student reopen and temporary cleanup")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--instructor-samples", action="store_true",
                        help="Keep instructor-only CSVs, submission ZIPs and checkers from this synthetic class.")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve(), instructor_samples=args.instructor_samples)
