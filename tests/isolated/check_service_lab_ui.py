"""Test a real maintenance archive and the field handoff in an offline Chrome session.

The school receipt and local lab inputs are synthetic. Physical acceptance and
authoritative signature verification remain outside this browser comparison.
"""
from argparse import ArgumentParser
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from check_service_guide import PINS
from scripts import build_service_kit as kit, build_service_lab as lab
from scripts.build_gradebook_delivery import _private
from scripts.deadlines_school import distribution
from scripts.qa_files import _cli_path, _read

SCHOOL, CURRENT = (kit.release.COMMITS[k][:12] for k in (1, 2))
ASSETS = ROOT / "docs/testing/assets/grade227/ui"
SUMMARY = "21403195f9040e99ee48e78908faa7dbda581b1eb2ffbae6994e3af93e4c3c12"
ADDED = ["transition", "attachment", "unresolved"]
IMAGE_NAMES = {"start.png", "practice.png", "seats.png"}


def sources(media):
    assert media.is_absolute() and media.resolve(strict=True) == media
    assert SCHOOL == distribution.VERSION == "3d1ca87cd4ba" and CURRENT == "81c570880dc0"
    for ed, pin in PINS.items():
        path = media / (kit.name(ed) + ".zip")
        assert kit.build(media, ed, path, verify=True)["sha256"] == pin
    path = media / lab.ZIP
    lab.build(media, path, check=True)
    blob = _read(path, lab.LIMIT)
    with ZipFile(BytesIO(blob)) as z:
        files = {f: z.read("lab/" + f) for f in ("START.html", "Review.html", "Lab.pyz", "Seat.pyz")}
    assert all(sha256(files[f]).hexdigest().encode() in files["START.html"] for f in ("Lab.pyz", "Seat.pyz"))
    return blob, dict(source_release=SCHOOL, release=CURRENT, kits=PINS, zip_sha256=sha256(blob).hexdigest(),
                      synthetic=True, offline=True, production_approved=False, redistribution_approved=False,
                      physical_seats=False)


def _exercise(page, helper, media, start, review, edition, target, images, extra):
    from playwright.sync_api import expect

    ui = helper.ui
    query = page.locator
    other = "standard" if edition == "google" else "google"
    archive = media / (kit.name(edition) + ".zip")
    picker, ready = query("#kit"), query("#prepare")
    status = dict(schema="autograde.dispatch-status.v1", dispatch_sha256=sha256(b"classroom").hexdigest(),
                  request_sha256=sha256(b"request").hexdigest(), state="active", issued_at=ui._time(-20))
    receipt = dict(schema="autograde.school-receipt.v1", ok=True, release=SCHOOL, verified_signatures=3,
                   recipient_matched=True, receiver_sha256=distribution.PIN, dispatch_sha256=status["dispatch_sha256"],
                   issued_at=status["issued_at"], runner_image=distribution.kit.school_grader.IMAGES[target.split("-")[1]],
                   prepared_server_files=505 if edition == "standard" else 506, verified_files=11,
                   target=target, edition=edition, action="prepare", **distribution.receipt.FLAGS)

    def load_docs():
        ui.files(page, "statusIn", status, pretty=True)
        ui.files(page, "receiptIn", receipt, pretty=True)

    def identity(row, schema):
        assert row["schema"] == schema and row["source_release"] == SCHOOL and row["release"] == CURRENT
        assert row["kit_sha256"] == PINS[edition] and row["request_sha256"] == status["request_sha256"]
        assert all(row[k] == receipt[k] for k in ("edition", "target", "dispatch_sha256"))
        assert row["production_approved"] is row["redistribution_approved"] is False

    def load_zip(path=archive, good=True):
        picker.set_input_files(path)
        expect(query("#kitState")).to_have_attribute("data-tone", "ok" if good else "bad")

    def next_step():
        expect(ready).to_be_enabled()
        ready.press("Enter")
        expect(query("#lesson")).to_be_visible()

    page.on("dialog", lambda dialog: dialog.accept())
    page.clock.install()
    page.goto(start)
    count = helper.layouts(page)
    expect(ready).to_be_disabled()
    load_docs()
    expect(ready).to_be_disabled()
    load_zip(media / (kit.name(other) + ".zip"))
    expect(query("#matched")).to_have_attribute("data-tone", "bad")
    expect(ready).to_be_disabled()
    load_zip(dict(name="empty.zip", mimeType="application/zip", buffer=b""), False)
    load_zip()
    expect(ready).to_be_enabled()
    if extra:
        # Test an actual unchanged-length bit flip in the archive, not just a wrong filename.
        content = bytearray(_read(archive, 36 << 20))
        content[100] ^= 1
        load_zip(dict(name=archive.name, mimeType="application/zip", buffer=bytes(content)), False)
        expect(ready).to_be_disabled()
        load_zip()
        expect(ready).to_be_enabled()
        for state in ("cancelled", "replaced"):
            ui.files(page, "statusIn", dict(status, state=state), pretty=True, good=False)
            expect(ready).to_be_disabled()
        ui.files(page, "statusIn", dict(status, dispatch_sha256="f"*64), pretty=True)
        expect(ready).to_be_disabled()
        ui.files(page, "statusIn", status, pretty=True)
        for delta in (dict(release=CURRENT), dict(production_approved=True), dict(receiver_sha256="a"*64),
                      dict(prepared_server_files=0), dict(recipient_matched=False)):
            ui.files(page, "receiptIn", dict(receipt, **delta), pretty=True, good=False)
            expect(ready).to_be_disabled()
        ui.files(page, "receiptIn", receipt, pretty=True)
        expect(ready).to_be_enabled()
        # Hold a real ZIP digest until after the clear action. It must not repopulate the kit.
        page.evaluate("""() => {
          const real = crypto.subtle.digest;
          let notify;
          window.deferred = new Promise(resolve => {notify = resolve;});
          crypto.subtle.digest = async function(...args){
            crypto.subtle.digest = real;
            const value = await real.call(this, ...args);
            return new Promise(done=>{
              window.resume = () => { done(value); return new Promise(r=>requestAnimationFrame(r)); };
              notify(true);
            });
          };
        }""")
        picker.set_input_files(str(archive))
        assert page.evaluate("Promise.race([window.deferred,new Promise(r=>setTimeout(()=>r(false),3500))])")
        expect(ready).to_be_disabled()
        query("#reset").click()
        page.evaluate("window.resume()")
        load_docs()
        expect(ready).to_be_disabled()
        load_zip()
    expect(ready).to_be_enabled()
    count += helper.layouts(page)
    if "start.png" not in images:
        # Keep the footer in a single viewport when checking the initial wizard.
        page.set_viewport_size(dict(helper.VIEW, height=page.evaluate("document.documentElement.scrollHeight")))
        page.evaluate("window.scrollTo(0,0)")
        expect(query("footer")).to_be_in_viewport(ratio=1)
        assert query("header").count() == 1
        images["start.png"] = page.screenshot(animations="disabled")
        page.set_viewport_size(helper.VIEW)
    next_step()

    tasks = query("#practice input[type=checkbox]")
    checked = query("#practice input:checked")
    size = 17 + int(edition == "google")
    expect(tasks).to_have_count(size)
    labels = query("#practice label b").all_text_contents()
    assert len(set(labels)) == size and all(k in labels for k, _ in helper.site.TASKS)
    ids = tasks.evaluate_all("nodes => nodes.map(el=>el.value)")
    assert ids[14:17] == ADDED and ("google" in ids) == (edition == "google")
    expect(query("#saveLesson")).to_be_disabled()
    tasks.first.press("Space")
    partial = helper.download(page, "#saveLesson")
    row = json.loads(partial)
    identity(row, "autograde.service-practice.v1")
    assert row["completed"] == ["publisher"]
    assert not {"seats", "operations", "ticket", "room", "readiness_at"} & row.keys()
    page.reload()
    expect(ready).to_be_disabled()
    load_zip()
    expect(ready).to_be_disabled()
    load_docs()
    next_step()
    expect(checked).to_have_count(0)
    tasks.nth(1).check()
    changes = [
        dict(request_sha256="f"*64), dict(dispatch_sha256="e"*64), dict(edition=other),
        dict(target=ui.TARGETS[(ui.TARGETS.index(target)+1) % 3]),
        dict(schema="autograde.classroom-practice.v1"), dict(release=SCHOOL), dict(source_release=CURRENT),
        dict(kit_sha256=PINS[other]), dict(production_approved=True), dict(redistribution_approved=True),
        dict(completed=row["completed"] * 2), dict(completed=["unknown"]), dict(completed=[]), dict(seats=[]),
        dict(saved=page.evaluate("new Date(Date.now()+360000).toISOString()"))
    ]
    for delta in changes:
        ui.files(page, "lessonIn", dict(row, **delta), pretty=True, good=False)
        expect(checked).to_have_count(1)
        expect(tasks.nth(1)).to_be_checked()
    page.clock.fast_forward(46*60_000)
    ui.files(page, "lessonIn", partial)
    expect(checked).to_have_count(2)
    page.clock.set_system_time(datetime.now().astimezone())
    query("#remainingTasks").press("Space")
    expect(query("#practice input:visible")).to_have_count(size-2)
    query("#remainingTasks").press("Enter")
    expect(query("#practice input:visible")).to_have_count(size)
    # Leave exactly one new item unfinished. A working room alone cannot finish a field review.
    for i in range(2, size):
        if i != 15:
            tasks.nth(i).check()
    expect(checked).to_have_count(size-1)
    count += helper.layouts(page)
    if "practice.png" not in images:
        page.mouse.move(0, 0)
        images["practice.png"] = helper.shot(page)
    query("#lessonNext").click()
    preliminary = ui.server(page, edition, target, extra)
    ui.stations(page, preliminary, False, None)
    helper.verify_operations(page, edition, False)
    expect(query("#download")).to_be_disabled()
    expect(query("#verdict")).to_contain_text("미확인")
    query("#editLesson").click()
    expect(checked).to_have_count(size-1)
    tasks.nth(15).check()
    full = helper.download(page, "#saveLessonBottom")
    identity(json.loads(full), row["schema"])
    assert json.loads(full)["completed"] == ids
    tasks.last.uncheck()
    ui.files(page, "lessonIn", full)
    expect(checked).to_have_count(size)
    query("#lessonNext").click()
    ui.files(page, "reportIn", preliminary, good=False)
    expect(query("#goSeats")).to_be_disabled()
    ticket, = ui.TICKET.findall(query("#serverCmd code").text_content())
    old = dict(ui._report(ticket, edition, "ubuntu"), target=target, release=SCHOOL, room="a"*64)
    ui.files(page, "reportIn", old, good=False)
    expect(query("#goSeats")).to_be_disabled()
    count += helper.layouts(page)
    report = ui.server(page, edition, target, False)
    if extra:
        page.clock.fast_forward(901000)
        expect(query("#expired")).to_be_visible()
        query("#returnPractice").click()
        expect(checked).to_have_count(size)
        query("#lessonNext").click()
        page.clock.set_system_time(datetime.now().astimezone())
        fresh = ui.server(page, edition, target, False)
        assert fresh["ticket"] != report["ticket"]
        report = fresh
    count += helper.layouts(page)
    if "seats.png" not in images:
        page.emulate_media(color_scheme="dark")
        with TemporaryDirectory(prefix="ag-field-ui-") as work:
            image = Path(work) / "checks.png"
            ui.stations(page, report, extra, image)
            images["seats.png"] = image.read_bytes()
        assert not os.path.lexists(work)
        page.emulate_media(color_scheme="light")
    else:
        ui.stations(page, report, extra, None)
    count += helper.layouts(page)
    helper.verify_operations(page, edition, extra)
    saved = helper.download(page, "#download")
    result = json.loads(saved)
    identity(result, "autograde.service-review.v1")
    assert result["ticket"] == report["ticket"] and result["room"] == report["room"]
    assert [s["seat"] for s in result["seats"]] == ["A", "B"]
    assert len(result["operations"]) == 7 and set(result["server_routes"]) == set(ui.PATHS)
    assert set(labels) <= set(result["manual"]) and len(set(result["manual"])) == size+4
    assert helper.download(page, "#again") == saved
    page.emulate_media(media="print")
    expect(query("#summary")).to_be_visible()
    page.emulate_media(media="screen")
    count += helper.layouts(page)
    with page.expect_popup() as popup:
        query("#back").click()
    other_page = popup.value
    other_page.wait_for_load_state()
    assert other_page.url == review and other_page.evaluate("window.opener === null")
    other_page.close()
    expect(query("#summary")).to_be_visible()
    return count, len(changes)


def run(media, blob, screenshots):
    from playwright.sync_api import sync_playwright
    from tests.isolated import check_deadlines_lab_ui as original

    # Keep the original school test callable and its older expected signatures untouched.
    helper = _private(original, "57a66a0206b619b6ef0108dc162a5d3caf6a5e9561836bf7babcfe9b9d2517e8")
    ui = helper.ui
    ui.package = SimpleNamespace(kit=distribution.kit, MANIFESTS=lab.MANIFESTS)
    ui._report = lambda *args: dict(original.ui._report(*args), release=CURRENT)
    images, errors = {}, []
    layouts = worksheets = flows = 0
    with TemporaryDirectory(prefix="ag-field-review-") as tmp:
        root = Path(tmp).resolve()
        with ZipFile(BytesIO(blob)) as z:
            for filename in ("lab/START.html", "lab/Review.html"):
                z.extract(filename, root)
        start, review = ((root / filename).as_uri() for filename in ("lab/START.html", "lab/Review.html"))
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            for edition, target in product(ui.EDITIONS, ui.TARGETS):
                ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                          viewport=helper.VIEW, reduced_motion="reduce", locale="ko-KR")
                ctx.set_default_timeout(4500)
                ctx.on("request", lambda r: errors.append("request")
                       if r.url not in (start, review) and not r.url.startswith("blob:") else None)
                ctx.on("weberror", lambda _: errors.append("weberror"))
                ctx.on("console", lambda m: errors.append("console") if m.type == "error" else None)
                page = ctx.new_page()
                page.on("websocket", lambda _: errors.append("websocket"))
                try:
                    n, negative = _exercise(page, helper, media, start, review, edition, target, images,
                                            target == ui.TARGETS[0])
                    assert not ctx.cookies() and not ctx.storage_state()["origins"]
                    assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                        !(await indexedDB.databases()).length && (!globalThis.caches || !(await caches.keys()).length)""")
                finally:
                    ctx.close()
                assert not errors, errors
                layouts += n
                worksheets += negative
                flows += 1
    assert not os.path.lexists(tmp) and flows == 6 and set(images) == IMAGE_NAMES
    if screenshots:
        assert screenshots.resolve() == screenshots and not screenshots.is_relative_to(media)
        screenshots.mkdir(mode=0o700)
        for name, data in images.items():
            with (screenshots / name).open("xb") as out:
                out.write(data)
    return dict(chrome=version, passed=True, editions=list(ui.EDITIONS), targets=list(ui.TARGETS),
                widths=list(ui.WIDTHS), themes=helper.THEMES, layouts=layouts, profiles=flows,
                worksheets_rejected=worksheets, school_report_rejected=flows, worksheet_resumed=flows,
                zip_selected_first=flows, wrong_edition_rejected=flows, corrupt_zip_rejected=2,
                late_digests_ignored=2, expired_sessions=2, expired_diagnostics=2,
                incomplete_worksheet_blocked=flows, prior_ticket_rejected=flows,
                external_requests=0, browser_errors=0, browser_storage_empty=True,
                print_checked=True, keyboard_checked=True, scratch_removed=True,
                screenshots={n: sha256(d).hexdigest() for n, d in images.items()} if screenshots else {})


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    actions = cli.add_mutually_exclusive_group()
    actions.add_argument("--screens", type=_cli_path)
    actions.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode):
        cli.error("Use Python 3.12 -IB with assertions enabled.")
    os.umask(0o077)
    payload, proof = sources(args.media)
    if args.verify:
        raw = _read(ASSETS / "summary.json", 8192)
        assert sha256(raw).hexdigest() == SUMMARY
        result = json.loads(raw)
        assert all(result[key] == value for key, value in proof.items())
        assert set(result["screenshots"]) == IMAGE_NAMES
        for name, pin in result["screenshots"].items():
            assert sha256(_read(ASSETS / name, 2 << 20)).hexdigest() == pin
    else:
        result = dict(proof, **run(args.media, payload, args.screens))
    print(json.dumps(result, sort_keys=True))
