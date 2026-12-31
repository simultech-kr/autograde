"""Check the standalone faculty editor against the shipping Python instructor archive importer."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

from autograde import assignment_admin as admin, assignment_documents
from autograde.course_admin import initialize_course_admin, CourseAdminService
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths

EDITOR = Path(__file__).resolve().parents[2] / "scripts" / "python_faculty_lesson.py"
COURSE = "come2201"


@pytest.fixture(scope="module")
def html():
    return runpy.run_path(str(EDITOR))["render"]().decode()


def test_isolated_reproducible_private_build(tmp_path, html):
    target = tmp_path.resolve() / "수업 준비.html"
    args = [sys.executable, "-ISB", str(EDITOR), "--output", str(target)]
    metadata = json.loads(subprocess.check_output(args, cwd=tmp_path, timeout=15))
    assert metadata == dict(sha256=hashlib.sha256(html.encode()).hexdigest(), bytes=len(html.encode()),
                            instructor_only=True)
    assert target.read_bytes() == html.encode()
    if os.name == "posix":
        assert not target.stat().st_mode & 0o077
    target.write_bytes(b"existing file")
    assert subprocess.run(args, capture_output=True, timeout=15).returncode
    assert target.read_bytes() == b"existing file"
    for tag in ("style", "script"):
        assert html.count(f"<{tag}>") == html.count(f"</{tag}>") == 1
        content = html.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        checksum = base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{checksum}'" in html
    assert "default-src 'none'" in html and "connect-src 'none'" in html
    assert all(term not in html for term in (
        "fetch(", "XMLHttpRequest", "localStorage", "sessionStorage", "indexedDB", "innerHTML",
        "new Worker(", "new Function(", "eval(", "unsafe-inline", "unsafe-eval", "document.cookie"))
    assert "정답 포함 · 학생 공유 금지" in html


def javascript(html, expression):
    """Run the actual bundled ZIP writer, reader and validation independently of browser availability."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Requires Node.js for the browser's ZIP writer")
    code = html.split("<script>")[1].split("function step(")[0]
    result = subprocess.run([node, "-"], input=(code + """
const assert = require("node:assert/strict");
(async()=>{
""" + expression + """
})().catch(error=>{console.error(error); process.exitCode=1;});
""").encode(), capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr.decode()
    return result.stdout


@pytest.fixture
def service(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path / "db").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    # The importer checks the configured image at service initialization; it must not run Python at import.
    monkeypatch.setattr(admin.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    return admin.AssignmentAdminService(
        state, paths, course_status=CourseAdminService(state).get_course,
        grading_runtime="docker", runner_image="registry.example.edu/python@sha256:" + "a"*64, languages=("python",))


def private_draft(service, raw, index):
    preview = service.preview_assignment_archive(COURSE, raw)
    assert preview["language"] == "python" and preview["practice_count"] >= 1
    draft = service.import_assignment_archive(COURSE, raw, creation_key=f"offline-lesson-request-{index}",
                                               review_sha256=preview["sha256"])
    assert draft["visibility"] == "draft" and draft["latest_check"] is None and not draft["can_publish"]
    assert draft["opens_at"] is draft["due_at"] is draft["published_assignment_id"] is None
    assert draft["title"] == preview["title"] and draft["result_policy"] == "immediate"
    assert {entry["role"] for entry in draft["uploads"]} == {"starter", "solution", "negative"}
    return draft


def test_every_offline_example_is_a_real_reopenable_private_portal_draft(html, service):
    raws = json.loads(javascript(html, """
        const data=[];
        for(const d of lessons){
          validate(d);
          const bytes=assignmentArchive(d,d.negative_score);
          const read=await readAssignmentArchive(bytes);
          validate(read);
          assert.deepEqual(assignmentArchive(read,read.negative_score),bytes);
          data.push(Buffer.from(bytes).toString("base64"));
        }
        process.stdout.write(JSON.stringify(data));
    """))
    from autograde.python_faculty import _examples
    examples = _examples()
    assert len(examples) == len(raws) == 12
    for index, (encoded, d) in enumerate(zip(raws, examples, strict=True)):
        raw = base64.b64decode(encoded)
        draft = private_draft(service, raw, index)
        assert draft["tests"] == d["tests"] and draft["negative_score"] == d["negative_score"]
        doc, roles = admin._read_assignment_archive(raw)
        with ZipFile(io.BytesIO(roles["starter"])) as starter:
            assert set(starter.namelist()) == {"README.md", "main.py"}
            assert starter.read("main.py").decode() == d["starter"]
            assert starter.read("README.md").decode() == assignment_documents.starter_readme(doc)


def test_feedback_and_handout_reject_pasted_answers_and_private_inputs(html):
    javascript(html, r"""
      const exercise=structuredClone(lessons[0]);
      exercise.solution="n = int(input())\n# double\nprint(n*2)\n";
      const leaked=structuredClone(exercise);
      leaked.task+="\n"+exercise.solution;
      assert.throws(()=>validate(leaked),/문제 설명.*정답/);
      leaked.task=exercise.task;
      leaked.starter=exercise.solution.split("\n").map(line=>"# "+line).join("\n");
      assert.throws(()=>checkDisclosure(leaked),/시작 코드.*정답/);
      const secret="830 723\n031 547\n";
      exercise.tests.push({...exercise.tests[0],public:false,input:secret});
      for(const field of ["evaluation","hint","input","output"]){
        const d=structuredClone(exercise);
        d.tests[0][field]="확인\n"+secret;
        assert.throws(()=>checkDisclosure(d),/비공개 입력/);
      }
      exercise.tests.at(-1).input="2\n";
      exercise.task+="\n2\n";
      checkDisclosure(exercise);
    """)


def test_refuse_oversize_answers_invalid_or_unsafe_cases_before_download(html):
    javascript(html, """
      function rejects(modify,reason){
        const d=structuredClone(lessons[0]);
        modify(d);
        assert.throws(()=>validate(d),reason);
      }
      rejects(d=>d.title=" ",/과제명/);
      rejects(d=>d.solution="가".repeat(11000),/32 KiB/);
      rejects(d=>d.starter="# TODO\\n"+d.solution,/정답/);
      rejects(d=>d.negative_score=total(d),/예상 점수/);
      rejects(d=>d.negative_score=NaN,/예상 점수/);
      rejects(d=>d.tests=[],/1~50/);
      rejects(d=>d.tests=Array(51).fill(d.tests[1]),/1~50/);
      rejects(d=>d.tests=Array(6).fill(d.tests[0]),/5개/);
      rejects(d=>d.tests.shift(),/연습 포함/);
      rejects(d=>d.tests[1].input=d.tests[0].input,/예상 출력/);
      rejects(d=>d.tests[0].weight=0,/배점/);
      rejects(d=>d.tests[1].weight=0.000000001,/배점/);
      rejects(d=>d.tests[0].hint="a".repeat(2049),/힌트/);
      rejects(d=>d.tests[0].input="파".repeat(1400),/4,096/);
      rejects(d=>d.tests[1].output="파".repeat(2800),/8,192/);
      rejects(d=>{d.tests[1].input="x".repeat(65536);d.tests.push(...Array(16).fill(d.tests[1]));},/1 MiB/);
      rejects(d=>{d.tests[1].input="파".repeat(65536);d.tests.push(...Array(5).fill(d.tests[1]));},/2 MiB/);
    """)


def test_chrome_offline_modify_preview_download_reopen_and_import(tmp_path, html, service):
    sync = pytest.importorskip("playwright.sync_api")
    target = tmp_path / "faculty.html"
    target.write_bytes(html.encode())
    with sync.sync_playwright() as pw:
        if Path(pw.chromium.executable_path).exists():
            browser = pw.chromium.launch()
        elif Path("/Applications/Google Chrome.app").is_dir() or shutil.which("google-chrome"):
            browser = pw.chromium.launch(channel="chrome")
        else:
            pytest.skip("Requires a local Chromium or Chrome installation")
        ctx = browser.new_context(offline=True, accept_downloads=True, color_scheme="dark",
                                  viewport={"width": 360, "height": 800})
        page = ctx.new_page()
        errors, requests = [], []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda req: requests.append(req.url))
        page.set_default_timeout(4000)
        page.goto(target.as_uri())
        assert page.is_disabled("#download") and page.input_value("#preset") == "addition"
        # Exercise the 400-code-point Python boundary, including a surrogate
        # pair at the cut. The practice ZIP must keep the full string.
        tail = "가" * 399 + "🌱" + "여기부터 생략"
        original = page.evaluate("() => current().tests[0].output")
        page.click("[data-step=grading]")
        first = page.locator("#cases details").first
        if not first.evaluate("d=>d.open"):
            first.locator("summary").click()
        first.locator("[name=output]").fill(tail)
        page.click("#preview")
        page.locator("#feedback-review > summary").click()
        public = page.locator("#feedback-content section").first
        assert "앞 400자" in public.inner_text() and "여기부터 생략" not in public.inner_text()
        assert public.locator(":scope > pre").last.text_content() == tail[:400]
        public.locator("summary").click()
        assert tail in public.inner_text() and "학생용 연습" in public.inner_text()
        assert page.evaluate("() => publicMaterial(current()).cases[0].output").startswith(tail)
        page.click("#close")
        first.locator("[name=output]").fill(original.rstrip("\n"))
        page.click("[data-step=problem]")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.check("#approve")
        page.once("dialog", lambda dialog: dialog.accept())
        accepted = page.locator("#starter").evaluate("""box=>{
          const data=new DataTransfer();
          data.setData("text/plain","x".repeat(24001));
          return box.dispatchEvent(new ClipboardEvent("paste",{clipboardData:data,bubbles:true,cancelable:true}));
        }""")
        assert not accepted and page.is_disabled("#download")
        page.check("#approve")
        page.fill("#title", "1주차 · 내 과제")
        assert page.is_disabled("#download") and not page.is_checked("#approve")
        page.fill("#task", "두 정수의 합을 출력하세요. <img src=x onerror=alert(1)>")
        page.click("[data-step=grading]")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#add")
        row = page.locator("#cases details").last
        row.locator("[name=title]").fill("숨긴 음수")
        row.locator("[name=input]").fill("-1 -16")
        row.locator("[name=output]").fill("-17")
        row.locator("[name=hint]").fill("음의 부호를 유지하세요.")
        assert page.text_content("#total") == "110점"
        page.click("#preview")
        assert "onerror=alert(1)" in page.inner_text("#public") and page.locator("#public img").count() == 0
        for hidden in ("숨긴 음수", "-1 -16", "음의 부호", "print(x + y)", "print(abs"):
            assert hidden not in page.inner_text("#public")
        page.click("#feedback-review summary")
        feedback = page.inner_text("#feedback-content")
        assert "음의 부호를 유지하세요." in feedback and "공개 입력" in feedback
        for hidden in ("숨긴 음수", "-1 -16", "print(x + y)", "print(abs"):
            assert hidden not in feedback
        page.click("#close")
        page.fill("#expected", "110")
        assert page.is_disabled("#approve")
        page.click("#fix")
        assert page.evaluate('document.activeElement.id') == "expected"
        page.fill("#expected", "60")
        page.check("#approve")
        with page.expect_download() as saved:
            page.click("#download")
        assert saved.value.suggested_filename == "Autograde-Instructor-Python.zip"
        archive = saved.value.path()
        saved_zip = archive.read_bytes()
        draft = private_draft(service, saved_zip, "own")
        assert draft["title"] == "1주차 · 내 과제" and len(draft["tests"]) == 3
        assert draft["tests"][-1]["input"] == "-1 -16\n" and draft["tests"][-1]["public"] is False
        page.set_input_files("#draft-proof-file", archive)
        sync.expect(page.locator("#draft-state")).to_have_attribute("data-status", "verified")
        page.click("#blank")
        assert page.input_value("#title") == ""
        page.set_input_files("#file", archive)
        sync.expect(page.locator("#title")).to_have_value("1주차 · 내 과제")
        assert not page.is_checked("#approve")
        page.check("#approve")
        with page.expect_download() as second:
            page.click("#download")
        assert second.value.path().read_bytes() == saved_zip
        page.fill("#title", "보존할 제목")
        page.set_input_files("#file", dict(name="wrong.zip", mimeType="application/zip", buffer=b"invalid"))
        sync.expect(page.locator("#fileIssue")).to_contain_text("유지")
        assert page.input_value("#title") == "보존할 제목"
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.select_option("#preset", "bicycle")
        assert page.input_value("#title") == "보존할 제목"
        page.once("dialog", lambda dialog: dialog.accept())
        page.select_option("#preset", "bicycle")
        assert page.input_value("#preset") == "bicycle"
        assert requests == [target.as_uri()] and not errors
        browser.close()
