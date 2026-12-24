"""Create a private transfer fixture by using the real R10.12 Mac teaching ZIP.

Run with Python 3.12 -IB, local Chrome, Playwright and the local Docker engine.
The output includes instructor-only answers. Never distribute it to students.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import runpy
import subprocess
import sys
import tempfile
import traceback
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
KIT = runpy.run_path(str(HERE / "verify_python_teaching_kit.py"))
BUILDER = runpy.run_path(str(ROOT / "scripts/build_python_class_review.py"))
RELEASE = "R10.12"
TITLE = "부호가 있는 두 정수의 합"


def _members(raw, expected):
    with ZipFile(BytesIO(raw)) as z:
        assert not z.comment and sorted(z.namelist()) == sorted(expected)
        assert not any(i.extra or i.comment for i in z.infolist())
        assert sum(i.file_size for i in z.infolist()) < 1 << 20
        return {name: z.read(name) for name in expected}


def _check(raw, assignment, samples):
    files = _members(raw, ("document.json", "download-info.json", "starter.zip",
                           "grading.zip", "solution.zip", "negative.zip"))
    info = json.loads(files["download-info.json"])
    assert re.fullmatch(r"draft_[a-zA-Z0-9_-]+", info["draft_id"])
    assert info == dict(draft_id=info["draft_id"], assignment_id=assignment, origin="web", unavailable={})
    doc = json.loads(files["document.json"])
    assert doc == dict(title=TITLE, description=doc["description"], mode="direct", language="python",
                       platform="linux", opens_at=None, due_at=None, result_policy="immediate",
                       tests=doc["tests"], negative_score=60)
    assert doc["description"].startswith("# " + TITLE)
    public, private = doc["tests"]
    assert public == dict(title="기본 덧셈", input="2 3\n", output="5\n", public=True, practice=True, weight=60,
                          evaluation="두 정수의 합을 한 줄로 출력합니다.", hint="숫자를 더하기 전에 정수로 바꾸세요.")
    assert private == dict(title="부호 확인", input="-10 1\n", output="-9\n", public=False, weight=40,
                           evaluation="음수 결과를 그대로 출력하는지 확인합니다.", hint="합이 음수인 경우의 부호를 확인하세요.")
    starter = _members(files["starter.zip"], ("README.md", "main.py"))
    assert starter["main.py"] == samples["starter"].encode()
    readme = starter["README.md"].decode()
    assert doc["description"] in readme and public["input"] in readme
    for text in (doc["description"], readme):
        for secret in (private["title"], private["input"].strip(), "print(x + y)", "print(abs(x + y))",
                       "990001", "990002", "990003", "bsub_"):
            assert secret not in text
    grading = _members(files["grading.zip"], ("solution/main.py", "negative/main.py", "tests.json"))
    assert json.loads(grading["tests.json"]) == dict(tests=doc["tests"], negative_score=60)
    for role in ("solution", "negative"):
        code = _members(files[role + ".zip"], ("main.py",))["main.py"]
        assert code == grading[role + "/main.py"] == samples[role].encode()


def _download(page, samples):
    page.bring_to_front()
    page.locator('[data-step="0"]').click()
    password = KIT["read_after_confirmation"](page, "#panel0 [data-copy=teacher]")
    detail = page.locator('#panel0 [data-link="assignment"]').get_attribute("href")
    assert re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/courses/[a-z0-9_-]+/instructor/assignments/[a-zA-Z0-9_-]+", detail)
    credentials = dict(origin="http://" + urlsplit(detail).netloc, username="instructor", password=password)
    with page.context.browser.new_context(service_workers="block", http_credentials=credentials) as context:
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(detail) else route.abort())
        teacher = context.new_page()
        assert teacher.goto(detail).ok
        teacher.get_by_role("link", name="등록 파일·제출물 다운로드", exact=True).click()
        expect(teacher.locator("main")).to_contain_text("제출 학생 1명 · 접수 2건")
        with teacher.expect_download() as completed:
            teacher.get_by_role("link", name="등록 자료 전체 다운로드", exact=True).click()
        assert completed.value.url == detail + "/downloads/all.zip"
        raw = completed.value.path().read_bytes()
        _check(raw, detail.rsplit("/", 1)[1], samples)
        return raw


def _exercise(browser, root, scratch):
    samples = KIT["guide_samples"](browser, root, scratch)
    proxy = "http://127.0.0.1:1"
    env = dict(os.environ, BROWSER="/bin/echo %s", HTTP_PROXY=proxy, HTTPS_PROXY=proxy,
               ALL_PROXY=proxy, NO_PROXY="localhost,127.0.0.1", PIP_INDEX_URL=proxy)
    with subprocess.Popen([root / "teacher/02-signal.command"], cwd=scratch, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True) as child:
        try:
            start = KIT["WATCH"](child).get(timeout=210)
            assert start, "The offline teacher launcher stopped before opening the class"
            with browser.new_context(locale="ko-KR", service_workers="block") as context:
                origin = start.partition("#")[0]
                errors = []
                context.on("weberror", lambda _: errors.append("script error"))
                context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin) else r.abort())
                page = context.new_page()
                page.add_init_script('Object.defineProperty(navigator, "clipboard", {value: undefined})')
                page.set_default_timeout(12_000)
                # Includes quick_draft, instructor validation, student preview, publication and two submissions.
                results = KIT["try_authoring"](page, start, samples, quick_folder=scratch)
                assert results["scores"] == [60, 100] and results["previous"] == 60
                raw = _download(page, samples)
                page.locator("#end").click()
                page.locator("#confirm").click()
                expect(page.locator("#message")).to_contain_text("종료")
                assert not errors and child.wait(timeout=45) == 0
                return raw
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=45)


def export(delivery, output):
    if os.path.lexists(output):
        raise FileExistsError("Choose a new output file")
    with tempfile.TemporaryDirectory(prefix="Python 수업 간 이동 ") as work:
        scratch = Path(work).resolve()
        # Execute only immutable copies of the locally pinned, audience-specific ZIPs.
        for role, name in (("instructor", BUILDER["TEACHER"]), ("student", BUILDER["LAB"])):
            raw = BUILDER["_pinned"](delivery / role / name, name, release=RELEASE)
            (scratch / name).write_bytes(raw)
        digest = BUILDER["REVIEWED_INPUTS"][RELEASE][BUILDER["TEACHER"]]
        root, _ = KIT["unpack"](scratch / BUILDER["TEACHER"], digest, scratch / BUILDER["LAB"], scratch)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
            raw = _exercise(browser, root, scratch)
            version = browser.version
        output.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
        with tempfile.NamedTemporaryFile(dir=output.parent) as staged:
            staged.write(raw)
            staged.flush()
            os.link(staged.name, output)
        return dict(release=RELEASE, teacher_sha256=digest, chrome=version, scores=[60, 100],
                    sha256=sha256(raw).hexdigest(), bytes=len(raw), instructor_only=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--delivery", type=Path,
                        default=ROOT / "build/python-class-demo/teaching-r1012/delivery" / RELEASE)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__ or sys.platform != "darwin" or platform.machine() != "arm64":
        parser.error("Use an Apple Silicon Mac with assertions enabled")
    try:
        report = export(args.delivery.resolve(), args.output)
    except FileExistsError:
        parser.error("Choose a new output file. The existing archive was preserved.")
    except Exception as exc:
        # Browser errors may quote the temporary tab key or page snapshots.
        frames = [f"{Path(f.filename).name}:{f.lineno}" for f in traceback.extract_tb(exc.__traceback__)
                  if Path(f.filename).resolve().parent == HERE]
        parser.error(" ".join(["Classroom export failed", type(exc).__name__, *frames]))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
