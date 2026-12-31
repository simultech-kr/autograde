"""Rehearse an actual Ubuntu classroom ZIP handoff. Generate only a disposable local QA signature."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
from playwright.sync_api import sync_playwright

import check_classroom55_receipt_browser as screen
import check_classroom55_receipt_cli as cli
from scripts import build_classroom55_receipt as receiver
from scripts import build_classroom61 as kit
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

TARGET = "ubuntu-amd64"
EDITION = "standard"
RECEIVER_PIN = "1c26baaef1d253dac6434a6d11e09825881662dd430740afc320a77b0765305b"
NAME = f"Autograde-Receipt-{kit.VERSION}.zip"


def verify_receipt(page, path, package, headers, fp):
    page.goto(path.as_uri())
    screen.choose(page, ("classroom", TARGET, EDITION), package)
    values = screen.packet(headers, fp, "classroom", package)
    screen.fill(page, values)
    screen.verify(page, "pass")
    other = screen.packet(headers, fp, "server", package)
    for field in ("manifest", "signature"):
        screen.put(page, field, other[field])
        screen.state(page, "idle")
        screen.verify(page, "fail", field)
        screen.put(page, field, values[field])
        screen.verify(page, "pass")
    page.select_option("#edition", "google")
    screen.state(page, "idle")


def visit(page, folder, work):
    root = folder / "START.html"
    page.goto(root.as_uri())
    assert page.locator("body").get_attribute("data-target") == TARGET
    assert page.locator("body").get_attribute("data-edition") == EDITION
    assert not page.is_visible("#verify")
    shots = {"installation.png": page.screenshot(animations="disabled")}
    page.check("#confirmed")
    assert page.is_visible("#verify")
    page.click('nav [href="#install"]')
    page.check("#proxy")
    for item in ("#setup", "#preflight"):
        assert page.inner_text(item).endswith(" --existing-proxy")
    page.click('nav [href="#launch"]')
    page.check("#fresh")
    assert page.is_visible("#existing") and not page.is_visible("#new-proxy")
    page.click('nav [href="#classroom"]')
    page.wait_for_selector('#classroom-title')
    shots["lesson.png"] = page.screenshot(animations="disabled")
    for name, selector in (("seats/START.html", "#room-size"), ("seats/PAIR.html", "#portal"),
                           ("classroom/START.html#student", "#student")):
        with page.expect_popup() as popup:
            page.locator(f'a[href="{name}"]').first.click()
        linked = popup.value
        linked.wait_for_selector(selector)
        if "#student" not in name:
            linked.close()
            continue
        invite = "https://campus.test:20010/app/student?course_key=come2201"
        linked.fill("#portal", invite)
        linked.fill("#ide", "https://campus.test:20000")
        linked.click("#apply")
        assert linked.get_attribute("#student .route a", "href") == invite
        with linked.expect_download() as event:
            linked.click("#save")
        student = work / "student.html"
        event.value.save_as(student)
        assert event.value.suggested_filename == f"Autograde-student-portal-{kit.VERSION}.html"
        raw = _read(student, 128 << 10).decode()
        assert not any(word in raw for word in ("<script", "file://", "check.py", "Autograde-Setup",
                                                 "classroom.json", "/instructor", "Google 계정"))
        linked.set_viewport_size(dict(width=390, height=844))
        linked.goto(student.as_uri())
        assert linked.locator("a").count() == 1 and linked.get_attribute("a", "href") == invite
        assert linked.evaluate("document.documentElement.scrollWidth <= innerWidth")
        shots["student.png"] = linked.screenshot(animations="disabled")
        linked.close()
    return shots


def exercise(options, work, result):
    directory = options.kit
    assert directory.name == kit.BASENAME
    checked = kit.build(options.media, directory, TARGET, EDITION, check=True)
    package = directory / checked["archive"]
    receiver_zip = _read(options.receiver / NAME, 10 << 20)
    assert kit.common.digest(receiver_zip) == RECEIVER_PIN
    with ZipFile(options.receiver / NAME) as archive:
        for name in ("VERIFY.html", cli.CLI):
            kit.receive._write(work / name, archive.read(name))
        catalogs = receiver.manifests(61)
        for scope, raw in catalogs.items():
            assert archive.read(f"manifests/{scope}/delivery.json") == raw
    row = kit.delivery._select(catalogs["classroom"], package.name, "institution")
    assert row["sha256"] == checked["sha256"] and row["size"] == checked["bytes"]
    fp, headers = cli.sign(work, catalogs)
    refused = Counter()
    case = work / "case"  # The negative tests keep their untouched originals at the case root.
    case.mkdir(mode=0o700)
    cli.one(work, directory.parent, case, fp, headers, "classroom", ("--classroom", EDITION, TARGET),
            row, refused, number=61)
    saved = case / "copy/verified/artifacts" / package.name
    assert "receiver_same_size_damage" in refused and "receiver_wrong_target" in refused
    kit.catalog.intake._artifact(saved, row)
    # Only the actual locally verified delivery provides pages for the browser test.
    site = work / "preview"
    site.mkdir(mode=0o700)
    with ZipFile(saved) as z:
        for name in ("START.html", "seats/START.html", "seats/PAIR.html", "classroom/START.html"):
            dest = site / name
            dest.parent.mkdir(mode=0o700, exist_ok=True)
            kit.receive._write(dest, z.read(name))
    with sync_playwright() as runner:
        browser = runner.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(offline=True, accept_downloads=True, locale="ko-KR",
                                      viewport=dict(width=1366, height=900), color_scheme="light")
        errors, requests = [], []
        context.on("request", lambda req: None if req.url.startswith(("file:", "blob:")) else requests.append(True))
        context.on("weberror", lambda _: errors.append(True))
        page = context.new_page()
        verify_receipt(page, work / "VERIFY.html", saved, headers, fp)
        images = visit(page, site, work)
        browser.close()
        assert not errors and not requests
    for name, data in images.items():
        kit.receive._write(options.output / name, data)
        assert _read(options.output / name, 1 << 20) == data
    result.update(release=kit.VERSION, receipt_sha256=RECEIVER_PIN, archive=package.name,
                  sha256=row["sha256"], synthetic_signature=True, signed_by_publisher=False,
                  cli_copy_verified=True, cli_refusals=dict(refused), offline_browser_verified=True,
                  browser_cross_manifest_refused=True, browser_cross_signature_refused=True,
                  student_only_export=True, images={key: sha256(data).hexdigest() for key, data in images.items()},
                  passed=True, production_approved=False,
                  temporary_file_bytes=sum(p.stat().st_size for p in work.rglob("*")
                                           if not p.is_symlink() and p.is_file()))


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "kit", "receiver", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    opts = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
             and os.getuid() == os.geteuid() != 0 and sys.platform == "darwin", "Use Python 3.12 -IB on Mac")
    _require(not any(opts.output.is_relative_to(p) for p in (opts.receiver, opts.kit)), "Choose a new directory")
    with qa_run.attempt(opts.output, opts.media) as (work, summary):
        exercise(opts, work, summary)


if __name__ == "__main__":
    os.umask(0o077)
    main()
