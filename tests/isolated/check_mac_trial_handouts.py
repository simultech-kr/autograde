"""Prepare ten separate student practice ZIPs using the installed R10.41 public template."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

from playwright.sync_api import sync_playwright


def prepare(root, output):
    resources = root / "Autograde Python.app/Contents/Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources and resources.parents[2] == root
    trial.verify_source(source)
    sys.path[:0] = [str(source / "src"), str(Path(__file__).resolve().parent)]
    from autograde import python_lab_browser as lab, python_semester as term
    from check_semester_student_labs import practice, public_only

    template = lab.read_template(source / "release" / lab.PACKAGE, packaged=True)
    if output.exists() or output.is_symlink():
        raise FileExistsError("Use a new directory for the student files.")
    lessons = {}
    with tempfile.TemporaryDirectory(dir=output.parent) as stage:
        work = Path(stage).resolve()
        result = work / "checked"
        result.mkdir()
        student = result / "student"
        student.mkdir()
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True) as browser:
            for key in term.STEPS:
                material = term.lesson(key)
                public = public_only(key, material)
                body = lab._render_zip(template, public, course=True)
                file = student / f"Autograde-Python-{key}.zip"
                file.write_bytes(body)
                with ZipFile(BytesIO(file.read_bytes())) as archive:
                    assert archive.namelist() == [lab.PAGE]
                    html = archive.read(lab.PAGE)
                start = html.index(lab._PREFIX) + len(lab._PREFIX)
                end = html.index(lab._SUFFIX, start)
                assert json.loads(html[start:end]) == [public]
                assert all(new.encode() in html and old.encode() not in html for old, new in lab._COURSE_GUIDANCE)
                assert lab._course_notices() in html
                path = work / lab.PAGE
                path.write_bytes(html)
                errors = []
                with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                         accept_downloads=False) as context:
                    context.set_default_timeout(12_000)
                    context.on("weberror", lambda _: errors.append("page error"))
                    context.on("request", lambda req: errors.append("unexpected request")
                               if req.url != path.as_uri() and not req.url.startswith(("blob:", "data:")) else None)
                    page = context.new_page()
                    page.on("websocket", lambda _: errors.append("websocket"))
                    page.goto(path.as_uri())
                    if key == "02-signal":
                        page.screenshot(path=result / "practice.png", full_page=True)
                    practice(page, public, material["negative.py"], portal=True)
                    assert page.url == path.as_uri() and len(context.pages) == 1
                    assert not page.evaluate("navigator.onLine")
                assert not errors
                assert file.read_bytes() == body
                lessons[key] = dict(title=public["title"], sha256=sha256(body).hexdigest(),
                                    public_examples=len(public["cases"]), practice="2/2", starter="0/2")
                print("Offline student handout verified", key, flush=True)
        assert len(lessons) == len(list(student.iterdir())) == 10
        report = dict(verified=10, lessons=lessons, offline=True, external_requests=0, production_approved=False)
        (result / "verified.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        if output.exists() or output.is_symlink():
            raise FileExistsError("The intended output has changed.")
        result.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    os.umask(0o077)
    prepare(args.prepared.resolve(), args.output.absolute())
