"""Review one synthetic workbook in an isolated R10.49.43 institutional course.

Run with Python 3.12 -IB and a local Docker context. The only accepted workbook
is the reviewed count-75, streak-80, best-4 fixture. No resident server is used.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
# The new handout only revises READ-ME.txt. Verify every nested lesson too.
WORKBOOKS = {
    "841798021c8de720c6744a536aa7eed2d0972ce927456f8d4d50960bdc4fbdb3",
    "da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a",
}
FILENAME = "Autograde-Python-count-75_streak-80_best-4-instructor.zip"


def private_only(session, lessons, receipt_url):
    import demo_python_class as demo

    web, _, course, _, pins, admin, _ = session
    drafts = admin.list_drafts(course)
    assert len(drafts) == len(lessons) == 3
    for row in drafts:
        draft = admin.get_draft(course, row["draft_id"])
        assert draft["visibility"] == "draft" and draft["revision"] == 1
        assert not draft["can_publish"] and not draft["latest_check"] and not draft["published_assignment_id"]
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM instructor_assignment_jobs").fetchone()
        assert not db.execute("SELECT 1 FROM bundle_assignment_releases").fetchone()
    client = demo.Browser(web)
    path = "/courses/" + course
    csrf = demo.field(client.request(path), "csrf")
    choices = client.request(path + "/login", form=dict(csrf=csrf, student_key="990002", password=pins["990002"]))
    assert "지금 수령할 수 있는 과제가 없습니다.".encode() in choices
    client.request(urlsplit(receipt_url).path, expected=(401, 403))
    for _, doc, *_ in lessons:
        assert doc["title"].encode() not in choices


def receive(teacher, base, session, package, lessons, dest):
    from check_python_term_transfer import capture
    from playwright.sync_api import expect

    web, _, course, password, _, admin, _ = session
    digest = sha256(package).hexdigest()
    assert digest in WORKBOOKS
    url = base + "/assignments/import-term"
    assert teacher.goto(base + "/assignments").ok
    teacher.locator('a[href*="/assignments/import-term"]').first.click()
    assert teacher.url.split("?")[0] == url
    form = teacher.locator("form[data-term-import]")
    submit = form.locator("[type=submit]")
    file = dict(name=FILENAME, mimeType="application/zip", buffer=package)

    def preview(blocked):
        form.locator("[name=file]").set_input_files(file)
        with teacher.expect_response(lambda r: r.url == url and r.request.method == "POST") as received:
            form.locator("[data-term-preview]").click()
        assert received.value.ok
        data = received.value.json()["preview"]
        assert data["workbook"] is True and data["sha256"] == digest
        expect(form.locator("[data-term-entry]")).to_have_count(3)
        expect(form.locator("[name=review_sha256]")).to_have_value(digest)
        expect(form.locator("[data-term-item]:disabled")).to_have_count(3 if blocked else 0)
        expect(submit).to_be_disabled()
        for idx, (row, (_, doc, *_)) in enumerate(zip(data["items"], lessons, strict=True)):
            assert row["index"] == idx and row["title"] == doc["title"] and row["complete"]
            assert row["test_count"] == 5 and row["max_score"] == 100
            assert row["public_count"] == row["practice_count"] == 3 and row["negative_score"] == 60
            assert bool(row["blocked"]) == blocked
            expect(form.locator("[data-term-entry]").nth(idx)).to_contain_text(row["title"])

    preview(False)
    assert not admin.list_drafts(course)
    expect(form.locator("[name=selection]")).to_have_value("0,1,2")
    capture(teacher, dest, "review")
    confirm = form.locator("[name=confirmed]")
    confirm.check()
    expect(submit).to_be_enabled()
    last = form.locator('[data-term-item="2"]')
    last.uncheck()
    expect(confirm).not_to_be_checked()
    expect(submit).to_be_disabled()
    expect(form.locator("[name=selection]")).to_have_value("0,1")
    last.check()
    expect(form.locator("[name=selection]")).to_have_value("0,1,2")
    fields = {name: form.locator(f"[name={name}]").input_value() for name in
              ("csrf", "creation_key", "review_sha256", "selection")}

    def request(**changes):
        auth = "Basic " + b64encode(("instructor:" + password).encode()).decode()
        return teacher.context.request.post(url, headers={"Origin": web.public_base_url, "Authorization": auth},
                                            multipart=dict(fields, file=file, confirmed="yes") | changes,
                                            max_redirects=0)

    assert request(csrf="x" * 43).status == 403
    assert request(review_sha256="0" * 64).status == 400
    assert not admin.list_drafts(course)
    confirm.check()
    submit.click()
    receipt = teacher.locator("[data-transfer-receipt]")
    links = receipt.locator('a[href*="/drafts/"]')
    expect(links).to_have_count(3)
    receipt_url = teacher.url
    assert receipt_url.startswith(url + "/receipts/")
    capture(teacher, dest, "receipt")
    private_only(session, lessons, receipt_url)
    again = request()
    assert again.status == 303 and again.headers["location"] == urlsplit(receipt_url).path
    assert request(selection="0,1").status == 409
    assert teacher.goto(url).ok
    preview(True)
    expect(form.locator("[name=selection]")).to_have_value("")
    assert teacher.goto(receipt_url).ok
    expect(links).to_have_count(3)
    private_only(session, lessons, receipt_url)
    return receipt_url


def exercise(session, browser, package, dest):
    import check_workbook_portal as single
    from check_mac_score_workshop import check_downloads
    from playwright.sync_api import expect

    course, admin = session[2], session[5]
    lessons = [(key, *single.lesson(raw)) for key, _, raw in single.unpack(package)]
    teacher, base, issues = single.open_teacher(session, browser)
    print("Teacher review, private drafts and receipt replay", flush=True)
    receipt_url = receive(teacher, base, session, package, lessons, dest)
    published = {}
    for idx, (key, doc, starter, answers) in enumerate(lessons):
        print(key, "explicit Docker validation and release", flush=True)
        if idx:
            assert teacher.goto(receipt_url).ok
        row = teacher.locator("[data-transfer-receipt] .download-item").nth(idx)
        expect(row).to_contain_text(doc["title"])
        row.locator('a[href*="/drafts/"]').click()
        expect(teacher.locator("[data-draft-revision]")).to_have_text("1")
        draft_id = urlsplit(teacher.url).path.rsplit("/", 1)[-1]
        assignment = single.validate_and_publish(teacher, admin, course, draft_id, doc, starter)
        assert assignment not in published
        with TemporaryDirectory() as temp:
            check_downloads(teacher, Path(temp), doc, starter, answers)
        published[assignment] = (key, doc, starter, answers)
    report = single.check_scores(session, teacher, base, issues, published, dest)
    return dict(report, private_drafts=3, automatic_grading_jobs=0, automatic_publications=0,
                reviewed_zip_files=1, duplicates_blocked=3, identical_retry_same_receipt=True,
                changed_selection_conflict=True, changed_digest_rejected=True, confirmation_resets=True,
                drafts_hidden_from_students=True, student_receipt_denied=True, incorrect_csrf_rejected=True,
                review_and_receipt_widths=[1320, 375, 320])


def run_installed(site, private, template, evidence, image, edition, digest):
    sys.path[:0] = [str(site), str(ROOT / "scripts")]
    import demo_python_class as demo
    from autograde import python_lab_browser as lab
    from playwright.sync_api import sync_playwright

    package = private.read_bytes()
    assert sha256(package).hexdigest() in WORKBOOKS
    with demo.classroom(image) as session, sync_playwright() as pw:
        workspace = session[-2].paths.root
        installed = workspace / "python-lab" / lab.PAGE
        installed.parent.mkdir(parents=True, exist_ok=True)
        installed.write_bytes(lab.read_template(template, packaged=True))
        with pw.chromium.launch(channel="chrome", headless=True) as browser:
            report = exercise(session, browser, package, evidence)
            report["chrome"] = browser.version
    assert not workspace.exists()
    for name, module in tuple(sys.modules.items()):
        if name == "autograde" or name.startswith("autograde."):
            assert Path(module.__file__).resolve().is_relative_to(site), name
    report.update(version="R10.49.43", edition=edition, sha256=digest, grading="Docker", image=image,
                  loopback=True, class_removed=True, teacher_package_sha256=sha256(package).hexdigest(),
                  production_approved=False)
    (evidence / "check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


def main():
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, required=True, help="R10.49.43 server directory")
    parser.add_argument("--edition", choices=["standard", "google"], default="standard")
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("package", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_bicycle_institution as release
    from build_workbook_institution import read_verified
    from faculty_live import IMAGE
    from python_source_4942 import load_engine

    raw = load_engine().read(Path(os.path.abspath(args.package)), 128 << 10)
    assert sha256(raw).hexdigest() in WORKBOOKS
    content, lab, pin = read_verified(Path(os.path.abspath(args.server)), args.edition)
    assert sha256(content).hexdigest() == pin
    if os.environ.get("DOCKER_HOST") or not subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            text=True, timeout=10).startswith("unix:///"):
        raise RuntimeError("A local Docker socket is required")
    subprocess.run(["docker", "image", "inspect", IMAGE], check=True, stdout=subprocess.DEVNULL)
    target = Path(os.path.abspath(args.output))
    assert target.parent.resolve(strict=True) == target.parent
    target.mkdir(mode=0o700)
    with TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        archive = work / (args.edition + ".tar.gz")
        archive.write_bytes(content)
        template = work / "lab.zip"
        template.write_bytes(lab)
        private = work / "teacher.zip"
        private.write_bytes(raw)
        with release.installed_site(release.builder(), archive, args.wheelhouse) as (site, _):
            env = {key: os.environ[key] for key in ("HOME", "PATH", "TMPDIR", "DOCKER_CONFIG", "DOCKER_CONTEXT")
                   if key in os.environ}
            script = ("import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
                      "from check_workbook_batch import run_installed;"
                      "run_installed(*map(Path,sys.argv[2:6]),*sys.argv[6:])")
            subprocess.run([sys.executable, "-IB", "-c", script, Path(__file__).resolve().parent,
                            site, private, template, target, IMAGE, args.edition, pin],
                           cwd=work, env=env, check=True, timeout=600)


if __name__ == "__main__":
    os.umask(0o077)
    main()
