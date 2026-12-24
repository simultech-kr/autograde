"""Exercise the pinned faculty ZIP in offline Chrome using its real public downloads."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_semester as demo
    from scripts import build_faculty_classroom as toolkit
finally:
    sys.path.pop(0)


def stage(teacher: Path, root: Path, classroom: Path | None = None, report: Path | None = None):
    delivery = demo.delivery
    raw = delivery._read(teacher.absolute(), delivery.RELEASES[demo.RELEASE]["instructor"][1])
    metadata = delivery._entry("instructor", raw, demo.RELEASE)
    expected = delivery.PREVIEWS[demo.PREVIOUS] | {demo.CHECKER} | {
        "samples/semester-" + name for name in demo.PAIRS}
    assert expected == delivery.PREVIEWS[demo.RELEASE]
    if classroom:
        metadata = toolkit.build(teacher, report, check=classroom)
        raw = delivery._read(classroom.absolute(), metadata["bytes"])
        assert sha256(raw).hexdigest() == metadata["sha256"]
        expected = expected | {toolkit.FIELD}
    with ZipFile(BytesIO(raw)) as package:
        assert sorted(package.namelist()) == sorted(expected)
        for name in expected:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(package.read(name))
    additions = demo.samples((root / demo.CHECKER).read_bytes())
    for path, data in additions.items():
        assert (root / path).read_bytes() == data
    return metadata


def downloaded(page, selector):
    with page.expect_download(timeout=25000) as saved:
        page.locator(selector).click()
    return saved.value.path().read_bytes()


def check_studio(page, context, folder):
    page.get_by_role("link", name="내 수업 과제 만들기").click()
    loc = page.locator
    expect(loc("#preset")).to_have_value("addition")
    expect(loc("#student-export")).to_be_disabled()
    loc("#studio-check").click()
    loc("#studio-start").click()
    expect(loc("#studio-message")).to_contain_text("모의 채점 통과", timeout=85000)
    results = loc(".trial-metrics strong").all_text_contents()
    assert results == ["100점", "60점", "0점"]
    loc("#studio-preview").click()
    expect(loc("#sample")).to_be_visible()
    loc("#close").click()
    expect(loc("#student-export")).to_be_disabled()
    loc("#approve").check()
    teacher = downloaded(page, "#download")
    with ZipFile(BytesIO(teacher)) as archive:
        question = json.loads(archive.read("document.json"))
        for kind in ("starter", "solution", "negative"):
            with ZipFile(BytesIO(archive.read(kind + ".zip"))) as source:
                question[kind] = source.read("main.py").decode()
    assert question["negative_score"] == 60
    with page.expect_file_chooser() as chooser:
        loc("#draft-verify").click()
    chooser.value.set_files(dict(name="Autograde-Instructor-Python.zip", mimeType="application/zip", buffer=teacher))
    expect(loc("#draft-state")).to_have_attribute("data-status", "verified")
    public = downloaded(page, "#student-export")
    with ZipFile(BytesIO(public)) as archive:
        assert archive.namelist() == ["Autograde-Python-Lab.html"]
        practice = archive.read(archive.namelist()[0])
    payload = practice.split(b'<script type="application/json" id="data">')[1].split(b"</script>")[0]
    cases = [dict(name=t["title"], input=t["input"], output=t["output"])
             for t in question["tests"] if t.get("public") and t.get("practice")]
    assert len(cases) == 1
    assert json.loads(payload)["lessons"] == [dict(id="assigned", topic="수업 과제", title=question["title"],
                                                  task=question["description"], starter=question["starter"], cases=cases)]
    assert all(question[key].strip().encode() not in practice for key in ("solution", "negative"))
    (folder / "public.html").write_bytes(practice)
    student = context.new_page()
    student.goto((folder / "public.html").as_uri())
    student.locator("#source").fill(question["solution"])
    student.locator("#run").click()
    expect(student.locator("#count")).to_have_text("1 / 1 통과", timeout=30000)
    student.close()
    page.go_back()
    return results


def check_pairs(page, root, out):
    for key in ("latest", "best"):
        for suffix in ("csv", "zip"):
            name = f"semester-{key}.{suffix}"
            data = downloaded(page, f'#pair-{key} a[href$=".{suffix}"]')
            assert data == (root / "samples" / name).read_bytes()
            (root / name).write_bytes(data)
    page.locator("#export a:not([download])").click()
    for chosen, archive, tone in (("latest", "latest", "ok"), ("best", "best", "ok"), ("latest", "best", "failed")):
        page.locator("#csv").set_input_files(root / f"semester-{chosen}.csv")
        page.locator("#zip").set_input_files(root / f"semester-{archive}.zip")
        page.locator("#start").click()
        expect(page.locator("#feedback")).to_have_attribute("data-tone", tone)
        if tone == "ok":
            expect(page.locator("#students")).to_have_text("3명")
            expect(page.locator("#review")).to_contain_text("미제출 1건")
            expect(page.locator("#submissions")).to_have_text("2건")
        else:
            expect(page.locator("#outcome")).to_contain_text("점수 CSV와 제출물 ZIP이 다릅니다")
    page.screenshot(path=out / "mixed.png", full_page=True)
    page.go_back()
    expect(page.locator("#decision")).to_have_text("2차 제출 · 100점")


def run(teacher: Path, out: Path, classroom=None, report=None):
    errors = []
    widths = [1366, 1024, 881, 768, 375, 320]
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        meta = stage(teacher, root, classroom, report)
        measured = "R10.39" if classroom else "R10.38"
        out.mkdir(mode=0o700, exist_ok=False)
        home = (root / "START-HERE.html").as_uri()
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome, chrome.new_context(
            offline=True, locale="ko-KR", service_workers="block", accept_downloads=True
        ) as context:
            def inspect(req):
                if not (req.url.startswith(root.as_uri() + "/") or
                        re.fullmatch(r"blob:null/[0-9a-f-]{36}", req.url) and req.resource_type == "script"):
                    errors.append("unexpected request")
            context.on("weberror", lambda err: errors.append(str(err.error)[:100]))
            context.on("console", lambda msg: errors.append(msg.text[:100]) if msg.type == "error" else None)
            context.on("request", inspect)
            page = context.new_page()
            page.on("websocket", lambda _: errors.append("socket"))
            page.set_default_timeout(8000)
            loc = page.locator
            for width in widths:
                page.set_viewport_size(dict(width=width, height=850))
                page.emulate_media(color_scheme="dark" if width == 375 else "light")
                page.goto(home)
                for href in loc("a[href]").evaluate_all("links => links.map(a => a.getAttribute('href'))"):
                    if href.startswith("#"):
                        assert loc(href).count() == 1
                    else:
                        assert (root / href).is_file() and (root / href).resolve().is_relative_to(root)
                expect(loc("#decision")).to_have_text("3차 제출 · 60점")
                for key, version, value in (("best", "second", "2차 제출 · 100점"),
                                            ("latest", "third", "3차 제출 · 60점"),
                                            ("best", "second", "2차 제출 · 100점")):
                    loc(f"[data-policy={key}]").click()
                    expect(loc("#decision")).to_have_text(value)
                    expect(loc("#" + version)).to_have_attribute("aria-current", "true")
                    expect(loc("#pair-" + key)).to_have_attribute("aria-current", "true")
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if width in (1366, 375):
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(path=out / f"start-{width}.png")
                loc("#pair-link").click()
                if width == 1366:
                    check_pairs(page, root, out)
                page.get_by_role("link", name="정산 파일 대조하기").click()
                for policy, tone in (("latest", "ok"), ("best", "ok"), ("mixed", "failed")):
                    loc(f"[data-example={policy}]").click()
                    expect(loc("#feedback")).to_have_attribute("data-tone", tone)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.go_back()
                expect(loc("#decision")).to_have_text("2차 제출 · 100점")
                if classroom and width in (1366, 320):
                    expect(page.get_by_role("link", name="실습실 점검")).to_have_attribute("href", toolkit.FIELD)
                    page.get_by_role("link", name="이 PC에서 Python 점검").click()
                    expect(page).to_have_url((root / toolkit.FIELD).as_uri())
                    expect(loc("#setup")).to_be_visible()
                    if width == 1366:
                        loc("#quick").click()
                        expect(loc("#trial-result")).to_have_attribute("data-kind","ok",timeout=28000)
                    page.go_back()
                    expect(loc("#decision")).to_have_text("2차 제출 · 100점")
                loc('[data-minutes="41"]').click()
                expect(loc("#solution")).to_have_text("1,000원")
                expect(loc("#partial")).to_have_text("500원")
                for _ in range(6):
                    loc("#next").click()
                expect(page).to_have_url(home + "#legacy")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if width == 1366:
                    scores = check_studio(page, context, root)
                    raw = downloaded(page, "footer a[download]")
                    demo.delivery._entry("student", raw, demo.RELEASE)
                    for label, name in [("포털 수업 3분 둘러보기", "PORTAL-TOUR.html"),
                                        ("직접 실행하고 채점하기", "Autograde-Python-Teaching.html"),
                                        ("60명 동시 제출 시험", "web-class.html")]:
                        page.get_by_role("link", name=label).click()
                        expect(page).to_have_url((root / name).as_uri())
                        if name == "web-class.html":
                            expect(loc("body")).to_contain_text(measured)
                            expect(loc("body")).to_contain_text("120건")
                        page.go_back()
                assert page.evaluate("localStorage.length + sessionStorage.length === 0")
                assert not errors, errors
            return dict(bundle=meta, offline=True, browser=chrome.version, widths=widths, synthetic=True,
                        studio=scores, public_cases=1, mixed_rejected=True, example_files=4, measured_release=measured,
                        instructor_pc=bool(classroom),
                        student_sha256=sha256(raw).hexdigest(), production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("teacher", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--classroom", type=Path)
    parser.add_argument("--report", type=Path)
    opts = parser.parse_args()
    if bool(opts.classroom) != bool(opts.report):
        parser.error("Pass --classroom and --report together.")
    print(json.dumps(run(opts.teacher, opts.evidence, opts.classroom, opts.report), ensure_ascii=False, indent=2))
