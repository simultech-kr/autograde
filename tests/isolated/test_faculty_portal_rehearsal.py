"""Exercise an offline faculty ZIP through a disposable installed HTTPS classroom."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

import test_institution_table_browser as classroom
import test_python_institution_install as installation
from test_faculty_studio import _save, _student, _verified_studio, _verify_download


# Reviewed history of the installed editor and its per-case interpreter edition.
STUDIO_PINS = {
    18_507_868: "44cb995fb1b44dfe73623fe93d578c3ac5fba467000f891c0ae82c7396462ead",  # protected startup, bulk
    18_487_100: "7857b49867c79997d98f31cd9243e4b71efe4522801243b9834d2ecddf8873f0",
    18_507_640: "feeab9d3a2fbc817c2d2d9c49e41ad54d173d7c0eb2c20134eee6978a7f3c768",  # saved handout comparison
    18_486_872: "4ea694d8691b19dd2706344312001b2188acd8c9d7be4245ad8720b3213ce3b7",
    18_498_224: "705e8b818d8541c2a4399636d81049d145a91584a41c62839cece5e60eb5691d",  # grading notice review
    18_495_891: "6d450864ebfd7f0884e3b273aa15fcc77147018bc320a74631974029fe42d153",  # bulk private tests
    18_477_456: "66b73c96258b0a0094057198cb92e9e432cd14ea5976ae855c34a7b04b8e6eb1",
    18_472_868: "cffc56ee4e36e614a577e4df1bead332e54d3424bed8f123ded084fb903fe070",
    18_467_960: "7f49fb1ffec3866410fd5af03e962b85ab63fa8e412b024641cbd69ae31f2c37",
    18_462_985: "8d2a232ba82f9ae7cb22b853133e5698d4fb96e14262e38e7d80c1b8f13281dc",
    18_466_977: "46c6314e65191ca37775745921787d8397dd113a24b78a95841bec2823a85fdb",
    18_464_661: "78b47f1f312d14e21f04d5f4de2670400fe42a74ea935dbfac0321cec9a463db",
}


def _reviewed_editor(downloaded):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    pins = run_path(str(scripts / "build_faculty_studio.py"))
    # The already distributed R10.35 portal still serves the original editor.
    if downloaded is not None:
        original = sha256(downloaded).hexdigest()
        if original in {"02b2484995a7c8ea86943953658c5e41bd99ce7f9faae698e5e0ae77c5644a04",
                        "a10cb907ff8b36bab814df9f92e2fca3da1eeab1d23001041a037aebcaf0eb73"}:
            return downloaded, True
        if original == pins["EDITOR"]:
            return downloaded, False
        if original in {"a6459f4e8142210e997e5a16f3b42a999623147327f8e6b9c2f0326929f25c74",
                        "deebe52c70f1e1051540db5b8ac311227f2fbb7bed77d31a7efacf43c8e710d3",
                        "4d326b66d35c7fc8fb0bc225ef12fbb16d2d93069ef5e6398d7eae6e504def01"}:
            return downloaded, True
    live = run_path(str(scripts / "python_faculty_lesson.py"))["render"]()
    if sha256(live).hexdigest() != pins["DRAFT_EDITOR"] or (downloaded is not None and downloaded != live):
        raise ValueError("Unexpected instructor editor returned by the portal")
    return live, True


def _faculty_sample(downloaded=None, installed_studio=None):
    """Use the editor's actual download, never an existing or user-supplied ZIP."""
    from playwright.sync_api import expect, sync_playwright

    from autograde.python_workshop import build_workshop
    from python_transfer_source import _check

    # Authenticate the installed editor even if this run also tests a portable ZIP.
    html, verify_save = _reviewed_editor(downloaded)
    portable = os.getenv("AUTOGRADE_FACULTY_BUNDLE")
    if portable:
        html, release = _verified_studio(portable)
        print("Verified portable instructor bundle", release, flush=True)
        verify_save = release in ("R10.35.2", "R10.38", "R10.39")
    if installed_studio is not None:
        assert sha256(installed_studio).hexdigest() == STUDIO_PINS.get(len(installed_studio))
        if portable:
            assert html == installed_studio, "Installed studio differs from the reviewed portable bundle"
        # Test the response bytes even when a second copy is available offline.
        html, verify_save = installed_studio, True
    studio = installed_studio is not None or bool(portable)
    lesson = build_workshop("python-addition")["document"]
    with TemporaryDirectory() as offline, sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser, browser.new_context(
        locale="ko-KR", offline=True, service_workers="block"
    ) as context:
        errors = []
        context.on("weberror", lambda _: errors.append("script error"))
        context.on("console", lambda msg: errors.append("console error") if msg.type == "error" else None)
        context.on("request", lambda req: errors.append("network request")
                   if req.url.startswith(("http:", "https:")) else None)
        page = context.new_page()
        # Open the same extracted file a professor uses. Injecting a large studio
        # into about:blank doesn't give its isolated runtime a file origin.
        path = Path(offline).resolve() / "MAKE-LESSON.html"
        path.write_bytes(html)
        page.goto(path.as_uri())
        assert page.url == path.as_uri()
        expect(page.get_by_test_id("lesson-preset")).to_have_value("addition")
        expect(page.get_by_test_id("lesson-title")).to_have_value(lesson["title"])
        confirm = page.get_by_test_id("lesson-confirm")
        download = page.get_by_test_id("lesson-download")
        expect(confirm).not_to_be_checked()
        expect(download).to_be_disabled()
        if studio:
            page.locator("#studio-check").click()
            page.locator("#studio-start").click()
            expect(page.locator("#studio-message")).to_contain_text("모의 채점 통과", timeout=45000)
            assert page.locator(".trial-metrics strong").all_text_contents() == ["100점", "60점", "0점"]
            page.locator("#studio-preview").click()
            print("Faculty studio · offline grading 100 / 60 / 0 before portal import", flush=True)
        else:
            page.locator("#preview").click()
        preview = page.locator("#public")
        expect(preview).to_contain_text("기본 덧셈")
        for secret in ("부호 확인", "-10 1", "print(abs(x + y))", "print(x + y)"):
            expect(preview).not_to_contain_text(secret)
        page.locator("#close").click()
        if studio:
            expect(page.locator("#student-export")).to_be_disabled()
        confirm.check()
        with page.expect_download() as received:
            download.click()
        assert received.value.suggested_filename == "Autograde-Instructor-Python.zip"
        path = received.value.path()
        assert 0 < path.stat().st_size < 1 << 20
        raw = path.read_bytes()
        if verify_save:
            _verify_download(page, raw)
        if studio:
            # Exercise the actual student's ZIP from the same editor session as
            # the private ZIP below. No alternate public package may substitute.
            blob = _save(page, "#student-export", "student")
            runtime = json.loads(html.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
            del runtime["studentShell"]
            presets = json.loads(html.split(b"const lessons=")[1].split(b";\nconst el=")[0])
            addition, = [item for item in presets if item["key"] == "addition"]
            assert addition["title"] == lesson["title"] and addition["tests"] == lesson["tests"]
            student = context.new_page()
            public = _student(blob, addition, runtime, student, Path(offline).resolve() / "public.html")
            assert public == 1
            print("Faculty studio · student ZIP contained only public material and ran in offline Chrome", flush=True)
        assert not errors

    # Only allow the reviewed preset through to server-side execution. Its ID is
    # null until publication; the bundle includes both instructor-only solutions.
    _check(raw, None, classroom.SAMPLES)
    with ZipFile(BytesIO(raw)) as archive:
        info = json.loads(archive.read("download-info.json"))
        assert json.loads(archive.read("document.json")) == lesson
    print("Offline Chrome · addition preview and instructor-only ZIP verified", flush=True)
    return dict(raw=raw, digest=sha256(raw).hexdigest(), info=info, doc=lesson, starter=classroom.STARTER)


def _installed_editor(teacher, root, web, base, screens, *, has_studio):
    """Stop if the installed page fails to match the independently built editor."""
    from playwright.sync_api import expect

    with classroom._teacher_page(teacher, root, web, base) as page:
        assert page.goto(web.public_base_url + base + "/assignments/new").ok
        panel = page.locator("[data-faculty-editor]")
        panel.locator("summary").click()
        expect(panel).to_contain_text("정답과 비공개 테스트")
        for width in (320, 1366):
            page.set_viewport_size({"width": width, "height": 920})
            assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            panel.screenshot(path=screens / f"editor-{width}.png")
        def download(label, filename, limit):
            button = panel.get_by_role("button", name=label, exact=True)
            confirm = panel.get_by_role("checkbox")
            confirm.uncheck()
            button.click()
            assert not panel.locator("form").evaluate("f => f.checkValidity()")
            confirm.check()
            with page.expect_download() as received:
                button.click()
            assert received.value.suggested_filename == filename
            path = received.value.path()
            assert 0 < path.stat().st_size <= limit
            return path.read_bytes()

        raw = download("Python 과제 편집기 받기", "Autograde-Python-Editor.html", (1 << 20) - 1)
        studio = None
        if has_studio:
            studio = download("모의 채점 편집기 받기", "MAKE-LESSON.html", max(STUDIO_PINS))
            print("Faculty portal · downloaded full studio from the installed server", flush=True)
        panel.get_by_role("link", name="교수자용 ZIP 가져오기").click()
        expect(page.locator("#assignment-archive")).to_be_visible()
        assert page.url.endswith("/assignments/import")
    print("Faculty portal · installed editor downloaded after private-device confirmation", flush=True)
    return raw, studio


def _check_installed_editor(content, archive_sha256, screens):
    """An optional portable demo must never hide a missing or stale server editor."""
    pins = run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_installation_review.py"))
    if archive_sha256 == pins["BROWSER_SETUP_KIT"]:  # R10.34 predates the editor.
        assert content is None
        return False
    assert content, "No instructor editor in the installed archive"
    html, drafts = _reviewed_editor(content)
    if archive_sha256 == pins["FACULTY_EDITOR_KIT"]:
        assert not drafts, "R10.35 must still provide the original reviewed editor"
        return False
    assert drafts, "The current installation must serve the draft-capable editor"
    from check_faculty_drafts import run
    with TemporaryDirectory() as offline:
        editor = Path(offline).resolve() / "Autograde-Python-Editor.html"
        editor.write_bytes(html)
        report = run(editor, screens / "drafts")
    assert report["passed"] and report["offline"] and not report["studio"]
    assert report["editor_sha256"] == sha256(content).hexdigest()
    print("Installed editor · exact download, encrypted draft, tamper rejection and offline restore passed",
          flush=True)
    return True


def _check_public_revisions(demo, teacher, admin, base, course, assignment):
    """Post directly to the installed service, independently of browser validation."""
    route = f"{base}/assignments/{assignment}/document"
    original = admin.get_assignment_document(course, assignment)
    assert original["revision"] == 0
    page = teacher.request(route)
    csrf = demo["field"](page, "csrf")
    safe = original["content"] + "\n\n정수 두 개를 한 줄에 입력합니다."
    form = dict(csrf=csrf, revision="0", confirm="yes")
    # The instructor's form can recover submitted text. The error banner and
    # the saved student-facing revision must not reveal it.
    for content, note, message in (
        (safe + "\n" + classroom.SOLUTION, "입력 보충", "정답 코드 전체"),
        (safe, "예시\n-10 1", "비공개 테스트 입력 전체"),
    ):
        response = teacher.request(route, expected=(400,), form=dict(form, content=content, change_note=note))
        alert = response.decode().partition('<div class="notice error" role="alert">')[2].partition("</div>")[0]
        assert message in alert and "print(x + y)" not in alert and "-10 1" not in alert
        assert admin.get_assignment_document(course, assignment) == original
        fresh = teacher.request(route)
        assert b"print(x + y)" not in fresh and b"-10 1" not in fresh
    success = teacher.request(route, form=dict(form, content=safe, change_note="입력 보충"))
    assert "설명 버전 1 저장 완료" in success.decode()
    updated = admin.get_assignment_document(course, assignment)
    assert updated["revision"] == 1 and updated["content"] == safe
    print("Installed guard · rejected answer and private input, preserved version, accepted safe revision",
          flush=True)


def test_faculty_portal_rehearsal(request, isolated_image, monkeypatch, tmp_path):
    option = request.config.getoption
    if not option("--rehearse-institution-install") or option("--python-editor-browser") != "chrome":
        pytest.skip("Requires an explicit disposable installation rehearsal and Chrome")
    if not option("--candidate-archive") or not option("--candidate-sha256"):
        pytest.skip("Provide the trusted installer and its independent SHA-256")
    if any(option(key) for key in ("--upgrade-from-archive", "--upgrade-from-sha256",
                                   "--institution-class-size", "--institution-web-class-size")):
        pytest.skip("Use a fresh installation separate from rollback and timed classes")
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    from institution_transfer import grade_downloads

    lab = os.environ.get("AUTOGRADE_STATION_LAB")
    monkeypatch.delenv("AUTOGRADE_STATION_LAB", raising=False)
    rotate = os.environ.get("AUTOGRADE_STATION_ROTATE")
    monkeypatch.delenv("AUTOGRADE_STATION_ROTATE", raising=False)
    if rotate is not None and (rotate != "1" or not lab):
        raise pytest.UsageError("AUTOGRADE_STATION_ROTATE=1 requires AUTOGRADE_STATION_LAB")
    original_zip = installation._check_practice_zip

    def capture_public_zip(root, code, payload):
        # The fixture first verifies the entire public shell and the exact
        # synthetic assignment. Preserve the download, never a submitted file.
        original_zip(root, code, payload)
        copy = tmp_path / "practice.zip"
        if copy.exists():
            assert copy.read_bytes() == payload
        else:
            with copy.open("xb") as stream:
                stream.write(payload)

    monkeypatch.setattr(installation, "_check_practice_zip", capture_public_zip)
    original = installation._check_precheck_lesson
    completed = []

    def exercise(demo, teacher, root, web, api, admin, phase, saved):
        original(demo, teacher, root, web, api, admin, phase, saved)
        if phase != "fresh":
            return
        if lab:
            from portal_station_check import exercise as check_station
            check_station(root, web, api, lab, tmp_path, rotate=rotate == "1")
        csrf = demo["field"](teacher.request("/instructor/admin"), "csrf")
        base = teacher.request("/instructor/courses", expected=(303,), form=dict(
            csrf=csrf, code="py104", name="Python 오프라인 과제 만들기", year="2026", semester="2",
            section="04", description="합성 수업"))
        course = base.split("/")[2]
        installation._start_course(teacher, base, csrf)
        # The shared transfer checks use synthetic seat 992002 for this section.
        pin = installation.enroll_one(demo, teacher, course, "992002")
        screens = tmp_path / "faculty"
        screens.mkdir(mode=0o700)
        has_editor = (root / "source/src/autograde/python_faculty.py").is_file()
        # _extract_release already validated the candidate tarball and its manifest.
        # Check that source independently of both the installed tree and the UI.
        marker = Path("src/autograde/python_faculty_studio.py")
        candidate = root.parent / "Autograde-Institution-Python" / "source"
        assert candidate.is_dir()
        has_studio = (candidate / marker).is_file()
        assert (root / "source" / marker).is_file() == has_studio
        assert not has_studio or has_editor
        content, studio = None, None
        if has_editor:
            content, studio = _installed_editor(teacher, root, web, base, screens, has_studio=has_studio)
            assert (studio is not None) == has_studio
        drafts = _check_installed_editor(content, option("--candidate-sha256"), screens)
        sample = _faculty_sample(content, studio)
        assignment = classroom._publish(teacher, root, web, base, course, admin, sample, screens)
        if has_editor:
            assert (screens / "readiness.png").stat().st_size > 0
        print("Faculty ZIP · private import, verified student preview and publication passed", flush=True)
        classroom._submit(demo, teacher, web, api, course, pin, assignment, sample, root)
        print("Faculty ZIP · 60 → 100 → 60, previous high, latest and best CSV/ZIP verified", flush=True)
        with classroom._teacher_page(teacher, root, web, base) as page:
            grade_downloads(page, web.public_base_url + base, screens,
                            checker=(candidate / "src/autograde/semester_check.py").is_file())
        if drafts:
            _check_public_revisions(demo, teacher, admin, base, course, assignment)
        completed.append(phase)

    monkeypatch.setattr(installation, "_check_precheck_lesson", exercise)
    installation.test_python_institution_from_clean_archive(request, isolated_image, tmp_path)
    assert completed == ["fresh"], "The selected installer did not run the faculty rehearsal"
