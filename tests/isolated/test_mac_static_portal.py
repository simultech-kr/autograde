"""Opt-in production routes over disposable loopback HTTPS, without a Next.js process.

Use the trusted local static build and a preloaded, immutable Python runner.
Keep the locally built public lab or its verified build cache in place.

AUTOGRADE_TEST_STATIC_ROOT="$ABS_STATIC" PYTHONPATH="$PWD/src" \
  .cache/asgi-acceptance/bin/python -B -m pytest -q -s -p no:cacheprovider \
  tests/isolated/test_mac_static_portal.py --classroom-nginx native \
  --python-editor-browser chrome --isolated-grading-image "$IMG" \
  --classroom-http-server uvicorn-asgi
"""
from hashlib import sha256
import http.client
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import urlencode

import pytest

import classroom_https
from classroom_https import LOOPBACK, ROOT
from python_web_classroom import _grant_browser
from test_python_https_classroom import _export, classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _expected_lesson, _stock_lab
from test_python_practice_portal import _download


def _launch_static(stack, root, digest, port):
    """Only change the web process. Reuse the real proxy, accounts, backend and grader."""
    child = subprocess.Popen(
        [sys.executable, "-ISB", str(ROOT / "scripts/mac_portal_static.py"),
         "--root", str(root), "--sha256", digest, "--port", str(port)],
        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        env={"PATH": os.defpath},
    )
    stack.callback(classroom_https._stop, child)
    for _ in range(120):
        if child.poll() is not None:
            break
        conn = http.client.HTTPConnection(LOOPBACK, port, timeout=2)
        try:
            conn.request("GET", "/app/healthz")
            if conn.getresponse().status == 200 and child.poll() is None:
                return
        except OSError:
            pass
        finally:
            conn.close()
        time.sleep(.1)
    pytest.fail("The static portal did not become ready on its isolated loopback port")


@pytest.fixture(autouse=True)
def static_portal(monkeypatch, request):
    path = os.environ.get("AUTOGRADE_TEST_STATIC_ROOT")
    if not path:
        pytest.skip("Set AUTOGRADE_TEST_STATIC_ROOT to an opt-in local static build")
    assert request.config.getoption("--classroom-nginx") == "native"
    assert request.config.getoption("--python-editor-browser")
    assert request.config.getoption("--isolated-grading-image")
    assert not any(os.environ.get(name) for name in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"))
    root = Path(path)
    assert root.is_absolute() and root.resolve(strict=True) == root
    manifest = root / "inventory.json"
    assert manifest.is_file() and not manifest.is_symlink()
    digest = sha256(manifest.read_bytes()).hexdigest()
    launches = []

    def launch(stack, unused_next_dir, port):
        _launch_static(stack, root, digest, port)
        launches.append(port)

    monkeypatch.setattr(classroom_https, "_launch_next", launch)
    yield
    assert len(launches) == 1
    assert sha256(manifest.read_bytes()).hexdigest() == digest


def _attempt(page, scope, assignment, source, passed, grade, previous, *, total=3, resume=None):
    from playwright.sync_api import expect

    get = page.get_by_test_id
    with page.expect_response(scope + "/practice.zip") as practice:
        get("practice-submitted-open" if resume is not None else "practice-open").click()
    assert practice.value.status == 200
    if resume is not None:
        expect(get("practice-editor-code")).to_have_value(resume)
    get("practice-editor-code").fill(source)
    with page.expect_response("**/app/python-lab/frame") as sandbox:
        get("practice-editor-run").click()
    assert sandbox.value.status == 200
    policy = sandbox.value.headers["content-security-policy"]
    assert all(rule in policy for rule in ("connect-src 'none'", "worker-src blob:", "wasm-unsafe-eval"))
    expect(get("practice-editor-results")).to_have_text(f"{passed} / {total} 통과", timeout=30_000)
    expect(page.locator('iframe[src="/app/python-lab/frame"]')).to_have_count(0)
    get("practice-editor-use").click()
    return _submit_preview(page, scope, assignment, source, grade, previous)


def _submit_preview(page, scope, assignment, source, grade, previous):
    from playwright.sync_api import expect

    get = page.get_by_test_id
    expect(get("web-submission-preview")).to_have_text(source)
    send = get("web-submission-send")
    expect(send).to_be_disabled()
    get("web-submission-confirm").check()
    with page.expect_response(scope + "/submissions") as accepted:
        send.click()
    assert accepted.value.status == 202
    receipt = accepted.value.json()["result"]
    assert not receipt["replayed"]
    sid = receipt["submission_id"]
    expect(get("web-submission-receipt")).to_have_attribute("data-submission-id", sid)
    article = page.locator(f'article[data-score-assignment="{assignment}"]')
    scores = article.locator("dd")
    expect(scores.nth(0)).to_have_text(f"{grade} / 100점", timeout=60_000)
    expect(scores.nth(1)).to_have_text(previous)
    overview = page.request.get(scope).json()["result"]["overview"]
    latest, = overview["latest"]
    assert latest["submission_id"] == sid and latest["score"] == grade
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    return article, sid


def test_static_portal_python_rehearsal(classroom_tls, faculty, request, tmp_path):
    """Admin MFA and teacher grants are verified by classroom_tls before Chrome opens."""
    from playwright.sync_api import expect, sync_playwright

    demo, _, session, instructor, base = classroom_tls
    web, _, course, _, passwords, admin, _ = session
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin)
    stock = _stock_lab(tmp_path)
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(stock, installed)
    assignment = demo["publish"](instructor, base, course, admin)
    scope = f"{origin}/student/api/course/{course}/assignments/{assignment}"
    practice = demo["build_workshop"]("python-bicycle")
    lesson = _expected_lesson(practice) | {"task": practice["document"]["description"]}
    code = ROOT / "src/autograde/workshops/python_bicycle/instructor"
    dashboard = origin + "/app?" + urlencode(dict(course_key=course, assignment_id=assignment))
    channel = request.config.getoption("--python-editor-browser")
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def page():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.set_default_timeout(20_000)
            return ctx.new_page()

        teacher = page()
        assert teacher.goto(origin + "/instructor/login").ok
        login = teacher.locator('form[action="/instructor/login"]')
        login.locator("input[name=username]").fill("faculty")
        login.locator("input[name=password]").fill(faculty[2])
        login.get_by_role("button", name="로그인", exact=True).click()
        expect(teacher).to_have_url(origin + "/instructor")
        assert teacher.goto(dashboard).ok
        expect(teacher.get_by_test_id("results-summary")).to_contain_text("제출 학생 0명")
        assert teacher.goto(f"{origin}{base}/assignments/{assignment}").ok
        _grant_browser(teacher, tmp_path)
        link = teacher.locator("[data-handoff-url]").input_value()
        assert link == f"{origin}/app/student?course_key={course}&assignment={assignment}"

        student = page()
        assert student.goto(link).ok
        form = student.locator("form:has(input[name=student_key])")
        form.locator("input[name=student_key]").fill("990003")
        form.locator("input[name=password]").fill(passwords["990003"])
        form.locator("button").first.click()
        student.get_by_role("button", name="나중에 선택하고 닫기").click()
        card = student.locator(f'article[data-assignment="{assignment}"]')
        expect(card).to_contain_text(lesson["title"])
        _download(student, card, scope + "/practice.zip", lesson, stock)
        student.get_by_role("navigation", name="수업 메뉴").get_by_role("link", name="내 점수").click()
        student.get_by_test_id("score-open-assignment").click()
        expect(student).to_have_url(link)
        article, first = _attempt(student, scope, assignment, (code / "partial.py").read_text(), 2, 60, "—")
        article.get_by_text("과제로 돌아가기", exact=True).click()
        article, second = _attempt(student, scope, assignment, (code / "solution.py").read_text(), 3, 100,
                                   "60 / 100점")
        assert first != second
        expect(article.get_by_text("+40점", exact=True)).to_be_visible()
        history = student.request.get(scope).json()["result"]["overview"]["history"]
        assert [row["submission_id"] for row in history] == [second, first]
        student.get_by_role("button", name="로그아웃", exact=True).click()
        expect(form).to_be_visible()
        assert student.request.get(scope).status in (401, 403)
        teacher.bring_to_front()
        assert teacher.goto(dashboard).ok
        expect(teacher.get_by_test_id("results-summary")).to_contain_text("제출 학생 1명")
        expect(teacher.get_by_test_id("current-score").first).to_contain_text("100 / 100점")
        expect(teacher.get_by_test_id("previous-best").first).to_contain_text("60 / 100점")
        assert not errors
    _export(instructor, base, submitted=1, missing=2)
    print("Static HTTPS · teacher and student profiles, public ZIP, browser Python, official grades "
          "60 → 100, distinct receipts, dashboard and logout verified", flush=True)
