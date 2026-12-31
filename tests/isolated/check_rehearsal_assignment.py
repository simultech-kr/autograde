"""Round trip a single synthetic, reweighted instructor assignment through the
approved editor, student handout, offline rehearsal and R10.49.11 server wheel.
Real browser, isolated SQLite, local pinned Docker image. No publishing.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
try:
    from check_professor_authoring_kit import validate
    from test_faculty_studio import _run, _save, _student, _verify_download
    from scripts import build_python_rehearsal as kit
finally:
    del sys.path[:2]

IMAGE = "docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
EXPECTED = "fc86dc9a085d2c02cbc0f4ebb27ae69b38d2b1d9222ccd4419a4aa59a649e8dc"


def tryout(root, temp):
    faults = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome, chrome.new_context(
            locale="ko-KR", accept_downloads=True, offline=True, service_workers="block") as context:
        context.on("weberror",lambda _:faults.append("browser"))
        context.on("request",lambda request:faults.append("network") if request.url.startswith(("http:", "https:")) else None)
        page = context.new_page()
        page.goto((root / "START.html").as_uri())
        page.locator("#tools").click()
        with page.expect_popup() as event:
            page.locator('a[href="MAKE-LESSON.html"]').click()
        editor = event.value
        editor.wait_for_load_state()
        assert editor.url == (root / "MAKE-LESSON.html").as_uri()
        raw = (root / "MAKE-LESSON.html").read_bytes()
        runtime = kit.teaching.portal.block(raw, "runtime")
        runtime.pop("studentShell")
        example = kit._lessons(raw)[0]
        title = "실습 01 · 정수 덧셈"
        example["task"] = example.pop("description").replace(example["title"], title)
        example["title"] = title
        get = editor.locator
        expect(get("#preset")).to_have_value("addition")
        get("#title").fill(title)
        get("#task").fill(example["task"])
        get("[data-step=keys]").click()
        get("[data-step=grading]").click()
        for i, weight in enumerate((70, 30)):
            row = get("#cases details").nth(i)
            if not row.evaluate("d=>d.open"):
                row.locator("summary").click()
            row.locator("[name=weight]").fill(str(weight))
            example["tests"][i]["weight"] = weight
        get("#expected").fill("70")
        expect(get("#student-export")).to_be_disabled()
        _run(editor, "모의 채점 통과")
        expect(get(".trial-metrics strong")).to_have_text(["100점", "70점", "0점"])
        get("#studio-preview").click()
        expect(get("#public")).to_contain_text(title)
        get("#close").click()
        get("#approve").check()
        private = _save(editor,"#download",kit.EXAMPLE)
        _verify_download(editor,private)
        assert sha256(private).hexdigest() == EXPECTED
        public = _save(editor,"#student-export","student")
        student = context.new_page()
        assert _student(public,example,runtime,student,temp / "student.html") == 1
        assert example["tests"][1]["input"].strip().encode() not in (temp / "student.html").read_bytes()
        student.close()
        editor.close()
        get = page.locator
        get("#close").click()
        get("#open").click()
        get("#file").set_input_files(dict(name=kit.EXAMPLE,mimeType="application/zip",buffer=private))
        expect(get("#title")).to_have_text(title)
        for n,(role,expected) in enumerate((("negative",70),("solution",100)),1):
            get("#samples").click()
            get("#"+role).click()
            if role == "solution":
                get("#accept").click()
            get("#submit").click()
            expect(get("#count")).to_have_text(str(n),timeout=25000)
            expect(get("#current")).to_have_text(f"{expected}점")
        expect(get("#previous")).to_have_text("70점")
        assert not faults, faults
    return private


def run(source, delivery):
    kit.delivery._check_tree(delivery,kit.build(source))
    with TemporaryDirectory() as directory:
        temp = Path(directory).resolve()
        private = tryout(delivery / "instructor-only",temp)
        # Never load the user's working server or an arbitrary Docker image.
        actual = subprocess.check_output(["docker","image","inspect","--format","{{.Id}}",IMAGE],
                                         text=True,timeout=15).strip()
        if actual != IMAGE.split("@")[1] or sha256(private).hexdigest()!=EXPECTED:
            raise ValueError("검증한 로컬 채점기와 합성 과제를 확인하세요.")
        installer = kit.teaching._read(source,"institution",kit.RELEASE)
        with ZipFile(BytesIO(installer)) as z:
            kit_data = z.read("standard/Autograde-Institution-Python.tar.gz")
        with tarfile.open(fileobj=BytesIO(kit_data),mode="r:gz") as tar:
            target = "Autograde-Institution-Python/source/release/school_autograde-0.1.0-py3-none-any.whl"
            # The real installer unpacks the wheel. The validation worker
            # copies assignment_admin_grader.py from its installed path.
            installed = temp / "site-packages"
            with ZipFile(BytesIO(tar.extractfile(target).read())) as wheel:
                wheel.extractall(installed)
        if "autograde" in sys.modules:
            raise RuntimeError("이미 불러온 서버 모듈이 있습니다.")
        sys.path.insert(0,str(installed))
        try:
            checked = validate(temp,private,IMAGE)
            module = sys.modules["autograde.assignment_admin"]
            assert Path(module.__file__).is_relative_to(installed)
        finally:
            sys.path.pop(0)
        return dict(checked,release=kit.RELEASE,student_examples=1,teacher_scores=[70,100],
                    archive_sha256=EXPECTED,passed=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("delivery",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("검증 시에는 Python 최적화 옵션을 끄세요.")
    print(json.dumps(run(args.source.absolute(),args.delivery.absolute())))
