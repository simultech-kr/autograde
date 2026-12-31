"""Import three independently authored Python lessons into one ephemeral .42 course.

Only the exact reviewed synthetic exercises may trigger Docker grading.
No institution credentials, resident server or checkout backend are used.
"""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
PINS = {
    "count-75": "eb5b2ff412871c63ffbc571268334a2c16ab115d94e69cca990b723e512214db",
    "streak-80": "527a3e6903abac68ebc597ab006dfcc202b8aa26052653976e8af6a8bb8f4011",
    "best-4": "ae449e190255864685d7e4d8f6e18a24e581d530e1a67675b0ae01518474974f",
}


def unpack(package):
    with ZipFile(BytesIO(package)) as outer:
        expected = {f"Autograde-Python-{key}-instructor.zip": key for key in PINS}
        assert len(set(outer.namelist())) == len(outer.namelist())
        assert set(outer.namelist()) - {"READ-ME.txt"} == expected.keys()
        assert sum(item.file_size for item in outer.infolist()) < 128 << 10
        archives = [(key, name, outer.read(name)) for name, key in expected.items()]
    assert all(sha256(raw).hexdigest() == PINS[key] for key, name, raw in archives)
    return archives


def publish(teacher, base, admin, course, name, raw, doc, starter, output):
    from playwright.sync_api import expect

    previous = {item["draft_id"] for item in admin.list_drafts(course)}
    assert teacher.goto(base + "/assignments/new").ok
    teacher.get_by_role("link", name="이전 과제 가져오기", exact=True).first.click()
    form = teacher.locator('form[action$="/assignments/import"]')
    form.locator("[name=file]").set_input_files(dict(name=name, mimeType="application/zip", buffer=raw))
    form.locator("[name=no_deadline]").check()
    form.get_by_role("button", name="저장 전 확인").click()
    expect(form.locator("[name=review_sha256]")).to_have_value(sha256(raw).hexdigest())
    expect(form.locator("[data-import-summary]")).to_contain_text(doc["title"])
    assert {item["draft_id"] for item in admin.list_drafts(course)} == previous
    form.locator("[data-import-summary]").screenshot(path=output / "preview.png")
    form.get_by_role("button", name="비공개 초안으로 가져오기").click()
    expect(teacher.locator("[data-draft-revision]")).to_have_text("1")
    draft_id, = {item["draft_id"] for item in admin.list_drafts(course)} - previous
    return validate_and_publish(teacher, admin, course, draft_id, doc, starter)


def validate_and_publish(teacher, admin, course, draft_id, doc, starter):
    from playwright.sync_api import expect

    draft = admin.get_draft(course, draft_id)
    assert draft["visibility"] == "draft" and not draft["can_publish"] and not draft["latest_check"]
    for field in ("title", "description", "tests", "result_policy", "negative_score"):
        assert draft[field] == doc[field]
    trust = teacher.locator("[name=trusted_code]")
    expect(trust).not_to_be_checked()
    trust.check()
    teacher.locator('form[action$="/checks"] button[type=submit]').click()
    link = teacher.locator("[data-student-preview-link]")
    expect(link).to_be_visible(timeout=120_000)
    validated = admin.get_draft(course, draft_id)
    assert validated["can_publish"] and not validated["published_assignment_id"]
    assert [(case["case"], case["score"], case["passed"]) for case in
            validated["latest_check"]["details"]["cases"]] == [("solution", 100, True), ("negative", 60, True)]
    with teacher.context.expect_page() as opened:
        link.click()
    tab = opened.value
    expect(tab.locator("[data-browser-readiness]")).to_contain_text("3/3")
    assert tab.locator("[data-preview-source]").text_content() == starter["main.py"]
    assert tab.locator("[data-preview-readme]").text_content() == starter["README.md"]
    tab.close()
    form = teacher.locator('form[action$="/publish"]')
    for field in ("[name=delivery][value=browser]", "[name=confirm_practice]", "[name=confirm_web]", "[name=confirm]"):
        form.locator(field).check()
    form.locator("button[type=submit]").click()
    expect(teacher.locator("#browser-setup")).to_contain_text("2/2")
    assignment = admin.get_draft(course, draft_id)["published_assignment_id"]
    assert assignment == urlsplit(teacher.url).path.split("/")[-1]
    return assignment


def open_teacher(session, browser):
    web, api, course, password, *_ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == urlsplit(api.public_base_url).hostname == "127.0.0.1"
    base = origin + f"/courses/{course}/instructor"
    teacher = browser.new_page(locale="ko-KR", service_workers="block", http_credentials=dict(
        origin=origin, username="instructor", password=password))
    teacher.context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
    issues = []
    teacher.context.on("weberror", lambda _: issues.append("browser error"))
    teacher.set_default_timeout(15_000)
    return teacher, base, issues


def lesson(raw):
    from check_mac_score_workshop import starter_files

    with ZipFile(BytesIO(raw)) as z:
        doc = json.loads(z.read("document.json"))
        starter = starter_files(z.read("starter.zip"))
        with ZipFile(BytesIO(z.read("grading.zip"))) as grading:
            answers = {role: grading.read(role + "/main.py").decode() for role in ("solution", "negative")}
    return doc, starter, answers


def exercise(session, browser, packages, dest):
    from check_mac_score_workshop import check_downloads

    course, admin = session[2], session[5]
    teacher, base, issues = open_teacher(session, browser)
    published = {}
    for key, name, raw in packages:
        print(key, "teacher import and Docker validation", flush=True)
        doc, starter, answers = lesson(raw)
        folder = dest / key
        folder.mkdir()
        assignment = publish(teacher, base, admin, course, name, raw, doc, starter, folder)
        assert assignment not in published
        with TemporaryDirectory() as tmp:
            check_downloads(teacher, Path(tmp), doc, starter, answers)
        published[assignment] = (key, doc, starter, answers)
    return check_scores(session, teacher, base, issues, published, dest)


def check_scores(session, teacher, base, issues, published, dest):
    import demo_python_class as demo

    web, api, course, _, pins, _, bundles = session
    receipts = set()
    exercises = []
    for assignment, (key, doc, starter, answers) in published.items():
        print(key, "accept and resubmit", flush=True)
        client = demo.connect(web, api, course, "990001", pins["990001"], assignment,
                              starter_source=starter["main.py"].encode())
        accepted, = client.request("/v1/accepted-assignments")["assignments"]
        assert accepted["course_key"] == course and accepted["assignment_id"] == assignment
        assert accepted["practice_examples"] == [
            {k: case[k] for k in ("title", "input", "output")} for case in doc["tests"] if case.get("practice")]
        first, partial = demo.submit(client, assignment, bundles, answers["negative"].encode())
        assert partial["score"] == 60 and not partial["previous_best"]
        failed = [item for item in partial["rubric"].values() if item["status"] == "failed"]
        assert len(failed) == 2 and all(item["hint"] for item in failed)
        final, graded = demo.submit(client, assignment, bundles, answers["solution"].encode())
        assert graded["score"] == 100 and graded["previous_best"]["score"] == 60
        assert client.request(f"/v1/submissions/{first}/result")["result"]["score"] == 60
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))
        receipts.update([first, final])
        exercises.append(dict(title=doc["title"], sha256=PINS[key], practice_examples=3,
                              feedback_items=len(failed), submission_scores=[60, 100], previous_best=60))
    assert len(receipts) == 6 and len(published) == 3
    assert teacher.goto(base + "/semester-results").ok
    with teacher.expect_download() as received:
        teacher.get_by_role("link", name="전체 학생 점수 CSV", exact=True).click()
    rows = list(csv.DictReader(StringIO(received.value.path().read_bytes().decode("utf-8-sig"))))
    assert len(rows) == 3
    for row in rows:
        submitted = row["학번"] == "990001"
        for lesson in exercises:
            mark = row[lesson["title"]]
            assert (float(mark) == 100 if submitted else mark == "")
        assert (float(row["총점"]) == 300 if submitted else row["총점"] == "")
    teacher.locator("section").filter(
        has=teacher.get_by_role("heading", name="학생별 과제 결과", exact=True)
    ).last.screenshot(path=dest / "semester.png")
    assert not issues
    return dict(exercises=exercises, synthetic_courses=1, synthetic_students=len(rows), receipts=len(receipts),
                semester_points=300, blank_non_submitters=2, instructor_browser_errors=0)


def run_installed(site, private, template, evidence, image, edition, digest):
    sys.path[:0] = [str(site), str(ROOT / "scripts"), str(Path(__file__).parent)]
    import demo_python_class as demo
    from autograde import python_lab_browser as lab
    from playwright.sync_api import sync_playwright

    package = private.read_bytes()
    assignments = unpack(package)
    with demo.classroom(image) as session, sync_playwright() as pw:
        workspace = session[-2].paths.root
        installed = workspace / "python-lab" / lab.PAGE
        installed.parent.mkdir(parents=True, exist_ok=True)
        installed.write_bytes(lab.read_template(template, packaged=True))
        with pw.chromium.launch(channel="chrome", headless=True) as browser:
            report = exercise(session, browser, assignments, evidence)
            report["chrome"] = browser.version
    assert not workspace.exists()
    for name, module in tuple(sys.modules.items()):
        if name == "autograde" or name.startswith("autograde."):
            assert Path(module.__file__).resolve().is_relative_to(site), name
    report.update(version="R10.49.42", edition=edition, sha256=digest, grading="Docker", image=image,
                  loopback=True, class_removed=True, teacher_package_sha256=sha256(package).hexdigest())
    (evidence / "check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


def main():
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, required=True, help="R10.49.42 server directory")
    parser.add_argument("--edition", choices=["standard", "google"], default="standard")
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("package", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_bicycle_institution as release
    from faculty_live import IMAGE
    from python_source_4942 import ARCHIVES, load_engine
    engine = load_engine()
    raw = engine.read(args.package.absolute(), 128 << 10)
    unpack(raw)
    if os.environ.get("DOCKER_HOST") or not subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            text=True, timeout=10).startswith("unix:///"):
        raise RuntimeError("A local Docker socket is required")
    subprocess.run(["docker", "image", "inspect", IMAGE], check=True, stdout=subprocess.DEVNULL)
    target = args.output.absolute()
    assert target.parent.resolve(strict=True) == target.parent
    target.mkdir(mode=0o700)
    size, pin = ARCHIVES[args.edition]
    content = engine.read((args.server / (args.edition + ".tar.gz")).absolute(), size)
    assert sha256(content).hexdigest() == pin
    with TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        archive = work / (args.edition + ".tar.gz")
        archive.write_bytes(content)
        files, _ = engine.archive(archive, args.edition, engine.RELEASES[42])
        template = work / Path(engine.LAB).name
        template.write_bytes(files["source/" + engine.LAB])
        private = work / "teacher.zip"
        private.write_bytes(raw)
        with release.installed_site(release.builder(), archive, args.wheelhouse) as (site, _):
            env = {key: os.environ[key] for key in ("HOME", "PATH", "TMPDIR", "DOCKER_CONFIG", "DOCKER_CONTEXT")
                   if key in os.environ}
            script = ("import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
                      "from check_workbook_portal import run_installed;"
                      "run_installed(*map(Path,sys.argv[2:6]),*sys.argv[6:])")
            subprocess.run([sys.executable, "-IB", "-c", script, Path(__file__).resolve().parent,
                            site, private, template, target, IMAGE, args.edition, pin],
                           cwd=work, env=env, check=True, timeout=600)


if __name__ == "__main__":
    os.umask(0o077)
    main()
