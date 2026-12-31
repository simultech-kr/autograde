"""Exercise the instructor quiz picker, ZIP interoperability and real local grading.

Use Python 3.12 -IB, the existing Chrome and a local Docker engine with the
approved image already installed. No persistent courses or accounts are used.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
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

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT.parent / "output"
TEACHING = OUT / "Autograde-Python-Workbook-R10.49.43/faculty/Autograde-Python-Teaching-Demo/workshop.html"
LAB = (OUT / "Autograde-Python-Bicycle-Mac-1.11/Autograde Python.app/Contents/Resources/Room"
       / "Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip")
WORKSHOP = "a1539e0180ae9c4c786f2a55609ea5a57f125f5b120017c34b1c76ab8eb0cbe9"
# Independent of the server's catalog. Only exercise synthetic, previously reviewed solutions.
PINS = {
    "count-85": "069ed2ad28407f26ccc2a91b858fced6cca7974dc8245a4d904ef15d0b14c68f",
    "streak-70": "1812a7819b142c1ad8f80d7f9b167c19b489d80d252976b8bce2a913f07196c6",
    "best-3": "e802223388a84df3ea6570abee219f52808f91cf53ed7d9a717e8dff926b9101",
}
SPEC = ",".join(PINS)


def offline_zips(browser, workshop):
    """Use the actual separate offline product to detect disagreement and check duplicate handling."""
    data = workshop.read_bytes()
    assert sha256(data).hexdigest() == WORKSHOP
    with TemporaryDirectory() as temp, browser.new_context(offline=True, service_workers="block") as ctx:
        source = Path(temp) / "workshop.html"
        source.write_bytes(data)
        tab = ctx.new_page()
        tab.goto(source.resolve().as_uri() + "#class-example")
        for pair in PINS:
            key, value = pair.split("-")
            tab.locator("#value-" + key).select_option(value)

        def export(keys):
            with tab.expect_download() as event:
                tab.locator("#pack-instructor").click()
            result = event.value
            assert result.suggested_filename == "Autograde-Python-" + "_".join(keys) + "-instructor.zip"
            package = result.path().read_bytes()
            result.delete()
            return dict(name=result.suggested_filename, mimeType="application/zip", buffer=package)

        full = export(PINS)
        tab.locator("#include-best").uncheck()
        tab.locator("#value-count").select_option("75")
        return full, export(("count-75", "streak-70"))


def lessons_from(package):
    from check_workbook_portal import lesson

    with ZipFile(BytesIO(package)) as archive:
        names = [f"Autograde-Python-{key}-instructor.zip" for key in PINS]
        assert archive.namelist() == ["READ-ME.txt", *names]
        for key, name in zip(PINS, names, strict=True):
            private = archive.read(name)
            assert sha256(private).hexdigest() == PINS[key]
            yield key, *lesson(private)


def review(teacher, base, session, offline, overlap, lessons, dest):
    from check_mac_score_workshop import inspect_public
    from check_python_term_transfer import capture
    from check_workbook_batch import private_only

    web, _, course, password, _, admin, _ = session
    url = base + "/assignments/import-term"
    assert teacher.goto(base + "/assignments/new").ok
    teacher.locator("[data-score-catalog-link]").first.click()
    form = teacher.locator("form[data-term-import]")
    catalog = form.locator("[name=catalog]")
    preview = form.locator("[data-term-preview]")
    submit = form.locator("[type=submit]")
    confirm = form.locator("[name=confirmed]")
    digest = sha256(offline["buffer"]).hexdigest()
    expect(form.locator("[data-catalog-panel]")).to_be_visible()
    expect(catalog).to_have_value("count-75,streak-80,best-4")
    for pair in PINS:
        key, value = pair.split("-")
        form.locator(f"[data-value={key}]").select_option(value)
    expect(catalog).to_have_value(SPEC)
    capture(teacher, dest, "catalog")
    for _, doc, _, answers in lessons:
        inspect_public(teacher.content(), answers, doc)
    examples = form.locator("[data-examples=streak]")
    examples.locator("summary").click()
    expect(examples).to_contain_text("71 72 69 70 70 75")
    capture(teacher, dest, "examples")
    examples.locator("summary").click()

    def post(response):
        return response.url == url and response.request.method == "POST"

    def no_upload(response):
        raw = response.request.post_data_buffer
        assert raw and SPEC.encode() in raw and b'name="catalog"' in raw and b'name="file"' not in raw

    def check(blocked=False, uploaded=False):
        with teacher.expect_response(post) as response:
            preview.click()
        assert response.value.ok
        if not uploaded:
            no_upload(response.value)
        view = response.value.json()["preview"]
        assert view["workbook"] is True and view["sha256"] == digest
        for (_, doc, _, _), item in zip(lessons, view["items"], strict=True):
            assert item["title"] == doc["title"] and item["test_count"] == 5 and item["max_score"] == 100
            assert item["practice_count"] == item["public_count"] == 3 and item["negative_score"] == 60
            assert bool(item["blocked"]) == blocked
        expect(form.locator("[name=review_sha256]")).to_have_value(digest)
        expect(form.locator("[data-term-entry]")).to_have_count(3)
        expect(form.locator("[data-term-item]:disabled")).to_have_count(3 if blocked else 0)
        expect(submit).to_be_disabled()

    check()
    expect(submit).to_have_text("비공개 초안 만들기")
    confirm.check()
    expect(submit).to_be_enabled()
    # Reopening the choices must invalidate the old confirmation and digest.
    form.locator("[data-edit-catalog]").click()
    form.locator("[data-include=best]").uncheck()
    expect(form.locator("[data-term-summary]")).to_be_hidden()
    expect(catalog).to_have_value("count-85,streak-70")
    expect(form.locator("[name=review_sha256]")).to_have_value("")
    expect(confirm).not_to_be_checked()
    expect(submit).to_be_disabled()
    form.locator("[data-include=best]").check()
    check()
    capture(teacher, dest, "review")
    fields = {key: form.locator(f"[name={key}]").input_value() for key in
              ("csrf", "creation_key", "selection", "review_sha256", "catalog")}
    assert fields["selection"] == "0,1,2"

    def attempt(**changes):
        auth = "Basic " + b64encode(("instructor:" + password).encode()).decode()
        return teacher.context.request.post(url, headers={"Origin": web.public_base_url, "Authorization": auth},
                                            multipart=dict(fields, confirmed="yes") | changes, max_redirects=0)

    assert attempt(csrf="invalid").status == 403
    assert attempt(catalog="count-85,streak-80,best-3").status == 400
    assert attempt(file=offline).status == 400
    assert not admin.list_drafts(course)
    confirm.check()
    with teacher.expect_response(post) as sent:
        submit.click()
    no_upload(sent.value)
    expect(teacher.locator('[data-transfer-receipt] a[href*="/drafts/"]')).to_have_count(3)
    receipt = teacher.url
    assert receipt.startswith(url + "/receipts/")
    capture(teacher, dest, "receipt")
    private_only(session, lessons, receipt)
    replay = attempt()
    assert replay.status == 303 and replay.headers["location"] == urlsplit(receipt).path
    assert attempt(selection="0,2").status == 409

    # Check both entry points on a fresh page. Only this second visit uploads ZIPs.
    assert teacher.goto(url + "#examples").ok
    for pair in PINS:
        key, value = pair.split("-")
        form.locator(f"[data-value={key}]").select_option(value)
    check(blocked=True)
    form.locator("[data-source-zip]").click()
    expect(form.locator("[data-term-summary]")).to_be_hidden()
    form.locator("[name=file]").set_input_files(offline)
    check(blocked=True, uploaded=True)
    capture(teacher, dest, "duplicate")
    # An overlapping workbook has a different digest. Only the identical
    # streak-70 lesson should be blocked, whichever source the teacher picks.
    def partial_review():
        with teacher.expect_response(post) as event:
            preview.click()
        assert event.value.ok
        rows = event.value.json()["preview"]
        assert rows["sha256"] == sha256(overlap["buffer"]).hexdigest() != digest
        assert [bool(item["blocked"]) for item in rows["items"]] == [False, True]
        expect(form.locator("[name=selection]")).to_have_value("0")
        expect(form.locator('[data-term-item="1"]')).to_be_disabled()
        expect(form.locator("[data-term-count]")).to_contain_text("합계 100점")
        expect(submit).to_be_disabled()

    form.locator("[name=file]").set_input_files(overlap)
    partial_review()
    form.locator("[data-source-catalog]").click()
    form.locator("[data-include=best]").uncheck()
    form.locator("[data-value=count]").select_option("75")
    expect(catalog).to_have_value("count-75,streak-70")
    partial_review()
    capture(teacher, dest, "partial")
    private_only(session, lessons, receipt)
    return receipt


def publish_and_submit_first(teacher, session, receipt, lesson):
    import demo_python_class as demo
    from check_mac_score_workshop import check_downloads
    from check_workbook_portal import validate_and_publish

    web, api, course, _, pins, admin, bundles = session
    key, doc, starter, answers = lesson
    assert key == "streak-70" and "THRESHOLD = 70" in starter["main.py"]
    assert teacher.goto(receipt).ok
    row = teacher.locator("[data-transfer-receipt] .download-item").filter(has_text=doc["title"])
    row.locator('a[href*="/drafts/"]').click()
    expect(teacher.locator("[data-draft-revision]")).to_have_text("1")
    draft = urlsplit(teacher.url).path.rsplit("/", 1)[-1]
    assignment = validate_and_publish(teacher, admin, course, draft, doc, starter)
    with TemporaryDirectory() as temp:
        check_downloads(teacher, Path(temp), doc, starter, answers)
    client = demo.connect(web, api, course, "990001", pins["990001"], assignment,
                          starter_source=starter["main.py"].encode())
    accepted, = client.request("/v1/accepted-assignments")["assignments"]
    assert accepted["practice_examples"] == [
        {k: case[k] for k in ("title", "input", "output")} for case in doc["tests"] if case.get("practice")]
    first, partial = demo.submit(client, assignment, bundles, answers["negative"].encode())
    assert partial["score"] == 60 and not partial["previous_best"]
    failures = [item for item in partial["rubric"].values() if item["status"] == "failed"]
    assert len(failures) == 2 and all(item["hint"] for item in failures)
    return client, assignment, first, partial


def resubmit_and_check(teacher, base, session, lesson, dest, client, assignment, first, partial):
    import demo_python_class as demo

    _, _, _, _, pins, _, bundles = session
    _, doc, _, answers = lesson
    failures = [item for item in partial["rubric"].values() if item["status"] == "failed"]
    assert len(failures) == 2 and all(item["hint"] for item in failures)
    last, final = demo.submit(client, assignment, bundles, answers["solution"].encode())
    assert first != last and final["score"] == 100 and final["previous_best"]["score"] == 60
    assert client.request(f"/v1/submissions/{first}/result")["result"]["score"] == 60
    client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    assert teacher.goto(base + "/semester-results").ok
    with teacher.expect_download() as download:
        teacher.get_by_role("link", name="전체 학생 점수 CSV", exact=True).click()
    scores = list(csv.DictReader(StringIO(download.value.path().read_bytes().decode("utf-8-sig"))))
    assert {r["학번"] for r in scores} == set(pins)
    for row in scores:
        for col in (doc["title"], "총점"):
            assert float(row[col]) == 100 if row["학번"] == "990001" else row[col] == ""
    teacher.locator("section").filter(
        has=teacher.get_by_role("heading", name="학생별 과제 결과", exact=True)
    ).last.screenshot(path=dest / "semester.png")
    # Follow the visible student row to the exact receipt, not a direct test URL.
    teacher.get_by_role("row").filter(has_text="990001").get_by_role(
        "link", name="과제별 점수·제출본", exact=True).click()
    teacher.get_by_role("link", name="접수 이력", exact=True).click()
    assert urlsplit(teacher.url).path.endswith("/submissions/" + last)
    header = teacher.locator(".review-head")
    expect(header).to_contain_text(doc["title"])
    expect(header.locator(".review-score strong")).to_have_text(["100 / 100", "60 / 100"])
    header.screenshot(path=dest / "progress.png")
    history = teacher.locator("#review-history")
    expect(history).to_contain_text("+40")
    expect(history).to_contain_text("#2 제출")
    expect(history).to_contain_text("#1 제출")
    history.get_by_role("link", name="직전 제출과 코드 비교", exact=True).click()
    assert urlsplit(teacher.url).path.endswith("/submissions/" + last + "/compare/" + first)
    expect(teacher.locator(".diff-added, .diff-removed").first).to_be_visible()
    return dict(title=doc["title"], validated_scores=[100, 60], explicit_publications=1,
                teacher_comparison=True, teacher_score_delta=40,
                submissions=[60, 100], failed_cases_with_hints=len(failures), previous_best=60,
                first_score_preserved=True, non_submitters_blank=2, student_downloads_verified=True)


def publish_and_grade(teacher, base, session, receipt, lesson, dest):
    first = publish_and_submit_first(teacher, session, receipt, lesson)
    return resubmit_and_check(teacher, base, session, lesson, dest, *first)


def main():
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Run Python 3.12 with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--lab", type=Path, default=LAB)
    parser.add_argument("--workshop", type=Path, default=TEACHING)
    parser.add_argument("--installed", type=Path, help="Optional installed institutional site-packages instead of src")
    args = parser.parse_args()
    site = (args.installed or ROOT / "src").resolve(strict=True)
    assert (site / "autograde" / "__init__.py").is_file()
    if args.installed:
        assert not (site / "autograde").resolve().is_relative_to(ROOT / "src")
    sys.path[:0] = [str(site), str(ROOT / "scripts"), str(Path(__file__).resolve().parent)]
    import demo_python_class as demo
    from autograde import python_lab_browser as lab
    from check_workbook_portal import open_teacher
    from faculty_live import IMAGE

    if os.environ.get("DOCKER_HOST") or not subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            text=True, timeout=10).strip().startswith("unix:///"):
        raise RuntimeError("A local Docker socket is required")
    subprocess.run(["docker", "image", "inspect", IMAGE], check=True, timeout=15, stdout=subprocess.DEVNULL)
    dest = args.output.absolute()
    assert dest.parent.resolve(strict=True) == dest.parent
    dest.mkdir(mode=0o700)
    with demo.classroom(IMAGE) as session, sync_playwright() as pw:
        workspace = session[-2].paths.root
        path = workspace / "python-lab" / lab.PAGE
        path.parent.mkdir(parents=True)
        path.write_bytes(lab.read_template(args.lab, packaged=True))
        with pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True) as browser:
            offline, overlap = offline_zips(browser, args.workshop)
            lessons = list(lessons_from(offline["buffer"]))
            teacher, base, errors = open_teacher(session, browser)
            receipt = review(teacher, base, session, offline, overlap, lessons, dest)
            result = publish_and_grade(teacher, base, session, receipt, lessons[1], dest)
            assert not errors
            result.update(chrome=browser.version, synthetic=True, loopback=True, image=IMAGE, grading="Docker",
                          spec=SPEC, workbook_sha256=sha256(offline["buffer"]).hexdigest(), uploaded_at_creation=False,
                          draft_count=3, automatic_publications=0, automatic_grading_jobs=0,
                          changed_after_preview_refused=True, invalid_csrf_refused=True, mixed_sources_refused=True,
                          duplicate_zip_entries_blocked=3, duplicate_native_entries_blocked=3, receipt_replay=True,
                          overlapping_native_and_zip_only_new_allowed=True,
                          private_drafts_hidden=True, browser_errors=0, widths=[1320, 375, 320])
    assert not workspace.exists()
    for name, module in tuple(sys.modules.items()):
        if name == "autograde" or name.startswith("autograde."):
            assert Path(module.__file__).resolve().is_relative_to(site), name
    result.update(class_removed=True, production_approved=False, backend="wheel" if args.installed else "checkout")
    (dest / "check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("PASS", SPEC, "private drafts, duplicate checks, 60→100, hints, score CSV and cleanup")


if __name__ == "__main__":
    os.umask(0o077)
    main()
