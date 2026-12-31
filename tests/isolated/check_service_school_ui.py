"""Exercise the current first-install school lab ZIP in offline Chrome.

All receipt, status, readiness and seat inputs are synthetic. The two simulated
seats and local checklist do not establish physical acceptance or approval.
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

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from scripts import build_service_lab_tools as tools
from scripts.build_gradebook_delivery import _private
from scripts.qa_files import _cli_path, _read
from scripts.service_school import distribution

ASSETS = ROOT / "docs/testing/assets/grade230/ui"
SCREEN = "0e893a109ef17c829c12ce55aa37e429d9a98900d70e0edae53a45fa8450eaae"
PAGES = ("tool/START.html", "tool/lab/START.html")
IMAGES = {"practice.png", "seats.png"}
RELEASE = "81c570880dc0"
TASKS = ("publisher login turnover draft grade code resubmit extension due scores restart "
         "history gradebook restore attachment unresolved").split()


def sources(media):
    from scripts import build_service_school_lab as lab

    assert media.is_absolute() and media.resolve(strict=True) == media
    assert lab.RELEASE == tools.RELEASE == distribution.VERSION == RELEASE
    archive = media / lab.ZIP
    meta = lab.build(media, archive, check=True)
    raw = _read(archive, 1 << 20)
    assert meta["zip_sha256"] == sha256(raw).hexdigest()
    with ZipFile(BytesIO(raw)) as zipped:
        pages = [zipped.read(name) for name in PAGES]
        for filename, pin in (("Lab.pyz", tools.LAB_PIN), ("Seat.pyz", tools.SEAT_PIN)):
            assert sha256(zipped.read("tool/lab/" + filename)).hexdigest() == pin
            assert pin.encode() in pages[1]
    assert distribution.PIN.encode() in pages[1] and RELEASE.encode() in pages[1]
    proof = dict(release=RELEASE, zip_sha256=meta["zip_sha256"], page_sha256=sha256(pages[1]).hexdigest(),
                 lab_sha256=tools.LAB_PIN, seat_sha256=tools.SEAT_PIN, receiver_sha256=distribution.PIN,
                 synthetic=True, offline=True, physical_seats=False, production_approved=False,
                 redistribution_approved=False)
    return pages, proof


def _order(page, ui, edition, target):
    from playwright.sync_api import expect

    token = (edition + "-" + target).encode()
    status = dict(schema="autograde.dispatch-status.v1", state="active", issued_at=ui._time(-1),
                  dispatch_sha256=sha256(b"trial-dispatch-" + token).hexdigest(),
                  request_sha256=sha256(b"trial-request-" + token).hexdigest())
    receipt = dict(schema="autograde.school-receipt.v1", release=RELEASE, edition=edition, target=target,
                   action="prepare", ok=True, recipient_matched=True, verified_signatures=3, verified_files=11,
                   receiver_sha256=distribution.PIN, issued_at=ui._time(-2), dispatch_sha256=status["dispatch_sha256"],
                   runner_image=distribution.kit.school_grader.IMAGES[target.split("-")[1]],
                   prepared_server_files=tools.PREPARED_COUNTS[edition], **distribution.receipt.FLAGS)
    ready = page.locator("#prepare")

    def open_lesson():
        expect(ready).to_be_disabled()
        ui.files(page, "statusIn", status, pretty=True)
        expect(page.locator("#statusIn p")).to_contain_text(status["issued_at"])
        expect(ready).to_be_disabled()
        ui.files(page, "receiptIn", receipt, pretty=True)
        ready.press("Enter")
        expect(page.locator("#lesson")).to_be_visible()
        expect(page.locator("#identity")).to_contain_text(RELEASE)

    expect(ready).to_be_disabled()
    ui.files(page, "receiptIn", receipt, pretty=True)
    expect(ready).to_be_disabled()
    ui.files(page, "statusIn", status, pretty=True)
    expect(ready).to_be_enabled()
    for change in (dict(state="cancelled"), dict(state="replaced"), dict(issued_at=ui._time(10))):
        ui.files(page, "statusIn", dict(status, **change), pretty=True, good=False)
        expect(ready).to_be_disabled()
    for change in (dict(dispatch_sha256="f"*64), dict(issued_at=ui._time(-15))):
        ui.files(page, "statusIn", dict(status, **change), pretty=True)
        expect(page.locator("#matched")).to_have_attribute("data-tone", "bad")
        expect(ready).to_be_disabled()
    ui.files(page, "statusIn", status, pretty=True)
    expect(ready).to_be_enabled()
    for change in (dict(release=distribution.PREVIOUS), dict(receiver_sha256=distribution.previous.PIN),
                   dict(prepared_server_files=tools.SOURCE_COUNTS[edition]), dict(recipient_matched=False),
                   dict(verified_signatures=2), dict(verified_files=10), dict(runner_image="unknown"),
                   dict(production_approved=True), dict(redistribution_approved=True), dict(installed=True)):
        ui.files(page, "receiptIn", dict(receipt, **change), pretty=True, good=False)
        expect(ready).to_be_disabled()
    page.locator("#reset").click()
    open_lesson()
    return status, receipt, open_lesson


def _flow(page, helper, start, wizard, edition, target, images):
    from playwright.sync_api import expect

    ui = helper.ui
    extra = target == ui.TARGETS[0]
    find = page.locator
    page.clock.install()
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(start)
    find("#open-lab").press("Enter")
    expect(page).to_have_url(wizard)
    expect(find("h1")).to_have_text("실습실 인수 점검")
    expect(find("#labPin")).to_have_text(tools.LAB_PIN)
    expect(find("#seatPin")).to_have_text(tools.SEAT_PIN)
    find("#order summary").press("Enter")
    expect(find("#order details")).to_contain_text("School-Intake.pyz --new")
    for width, columns in ((680, 1), (681, 2)):
        page.set_viewport_size(dict(helper.VIEW, width=width))
        assert find("#order .pair").evaluate("n => getComputedStyle(n).gridTemplateColumns.split(' ').length") == columns
    for theme in helper.THEMES:
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == theme
    layouts = helper.layouts(page)
    status, receipt, reopen = _order(page, ui, edition, target)

    def identity(data, schema):
        assert data["schema"] == schema and data["request_sha256"] == status["request_sha256"]
        assert all(data[k] == receipt[k] for k in ("dispatch_sha256", "release", "edition", "target"))
        assert data["production_approved"] is data["redistribution_approved"] is False

    tasks = find("#practice input[type=checkbox]")
    checked = find("#practice input:checked")
    ids = TASKS + (["google"] if edition == "google" else [])
    assert tasks.evaluate_all("nodes => nodes.map(n => n.value)") == ids
    labels = find("#practice label b").all_text_contents()
    assert len(set(labels)) == len(ids) and all(k in labels for k, _ in helper.site.TASKS)
    assert labels[14:16] == ["연습 ZIP 수신", "중단된 채점 확인"]
    expect(find("#practice")).to_contain_text("45분")
    assert ("Google 연동" in labels) == (edition == "google")
    expect(find("#saveLesson")).to_be_disabled()
    tasks.first.press("Space")
    draft = helper.download(page, "#saveLesson")
    sheet = json.loads(draft)
    identity(sheet, "autograde.classroom-practice.v1")
    assert sheet["completed"] == ["publisher"]
    assert not {"operations", "ticket", "room", "seats", "readiness_at"} & sheet.keys()
    page.reload()
    reopen()
    expect(checked).to_have_count(0)
    tasks.nth(1).check()
    bad = [
        dict(request_sha256="e"*64), dict(dispatch_sha256="e"*64), dict(release=distribution.PREVIOUS),
        dict(edition="google" if edition == "standard" else "standard"),
        dict(target=ui.TARGETS[(ui.TARGETS.index(target)+1) % len(ui.TARGETS)]),
        dict(schema="autograde.service-practice.v1"), dict(production_approved=True),
        dict(redistribution_approved=True), dict(completed=[]), dict(completed=["transition"]),
        dict(completed=sheet["completed"] * 2), dict(seats=[]), dict(saved="2020-01-01T01:00:00.000Z"),
        dict(saved=page.evaluate("new Date(Date.now()+360000).toISOString()")),
    ]
    for change in bad:
        ui.files(page, "lessonIn", dict(sheet, **change), pretty=True, good=False)
        expect(checked).to_have_count(1)
        expect(tasks.nth(1)).to_be_checked()
    page.clock.fast_forward(46*60_000)
    ui.files(page, "lessonIn", draft)
    expect(checked).to_have_count(2)
    page.clock.set_system_time(datetime.now().astimezone())
    for i, task in enumerate(ids[2:], 2):
        if task not in ("attachment", "unresolved"):
            tasks.nth(i).check()
    layouts += helper.layouts(page)
    remaining = find("#remainingTasks")
    remaining.press("Enter")
    expect(remaining).to_have_attribute("aria-pressed", "true")
    expect(find("#practice input:visible")).to_have_count(2)
    find("#lesson summary").press("Enter")
    expect(find("#lesson details")).to_contain_text("재제출하지 마세요")
    layouts += helper.layouts(page)
    if "practice.png" not in images:
        page.mouse.move(0, 0)
        images["practice.png"] = helper.shot(page)
    find("#lesson summary").press("Enter")
    remaining.press("Space")
    expect(find("#practice input:visible")).to_have_count(len(ids))
    missing, other = ("attachment", "unresolved") if edition == "standard" else ("unresolved", "attachment")
    tasks.nth(ids.index(other)).check()

    # A passing connection and diagnostic cannot replace a missing classroom check.
    find("#lessonNext").click()
    expect(find("#steps li").nth(1)).to_contain_text("미확인")
    previous = ui.server(page, edition, target, extra)
    ui.stations(page, previous, False, None)
    helper.verify_operations(page, edition, False)
    expect(find("#download")).to_be_disabled()
    expect(find("#verdict")).to_contain_text("미확인")
    find("#editLesson").click()
    expect(checked).to_have_count(len(ids) - 1)
    tasks.nth(ids.index(missing)).check()
    full = helper.download(page, "#saveLessonBottom")
    identity(json.loads(full), sheet["schema"])
    assert json.loads(full)["completed"] == ids
    tasks.last.uncheck()
    ui.files(page, "lessonIn", full)
    expect(checked).to_have_count(len(ids))
    find("#lessonNext").click()
    ticket, = ui.TICKET.findall(find("#serverCmd code").text_content())
    assert ticket != previous["ticket"]
    for stale in (previous, dict(previous, ticket=ticket, release=distribution.PREVIOUS)):
        ui.files(page, "reportIn", stale, good=False)
        expect(find("#goSeats")).to_be_disabled()
    layouts += helper.layouts(page)
    report = ui.server(page, edition, target, False)
    if extra:
        page.clock.fast_forward(901_000)
        expect(find("#expired")).to_be_visible()
        if edition == "standard":
            find("#restart").click()
        else:
            find("#returnPractice").click()
            expect(checked).to_have_count(len(ids))
            find("#lessonNext").click()
        page.clock.set_system_time(datetime.now().astimezone())
        fresh = ui.server(page, edition, target, False)
        assert fresh["ticket"] != report["ticket"]
        report = fresh
    layouts += helper.layouts(page)
    if "seats.png" not in images:
        page.emulate_media(color_scheme="dark")
        with TemporaryDirectory(prefix="ag-lab-seats-") as work:
            image = Path(work) / "seats.png"
            ui.stations(page, report, extra, image)
            images[image.name] = image.read_bytes()
        assert not os.path.lexists(work)
        page.emulate_media(color_scheme="light")
    else:
        ui.stations(page, report, extra, None)
    layouts += helper.layouts(page)
    helper.verify_operations(page, edition, extra)
    saved = helper.download(page, "#download")
    result = json.loads(saved)
    identity(result, "autograde.classroom-review.v2")
    assert result["status_at"] == status["issued_at"]
    assert all(result[k] == report[k] for k in ("ticket", "room"))
    assert [s["seat"] for s in result["seats"]] == ["A", "B"]
    assert len({s["run"] for s in result["seats"]}) == 2
    assert all(s["ok"] and s["room"] == report["room"] and set(s["checks"]) == set(ui.PATHS)
               and set(s["checks"].values()) == {"ok"} for s in result["seats"])
    assert len(set(result["operations"])) == 7 and set(result["server_routes"]) == set(ui.PATHS)
    assert set(labels) <= set(result["manual"]) and len(set(result["manual"])) == len(ids) + 4
    assert helper.download(page, "#again") == saved
    page.emulate_media(media="print")
    expect(find("#summary")).to_be_visible()
    expect(find("#summary")).to_contain_text(RELEASE)
    expect(find("#print")).to_be_hidden()
    page.emulate_media(media="screen")
    layouts += helper.layouts(page)
    find("#back").click()
    expect(page).to_have_url(start)
    return layouts, len(bad), int(extra)


def run(pages, screens):
    from playwright.sync_api import sync_playwright
    from tests.isolated import check_deadlines_lab_ui as original

    # Reuse the archived browser scenarios with private globals. The old
    # receiver, report builder and diagnostics remain callable for that ZIP.
    helper = _private(original, "57a66a0206b619b6ef0108dc162a5d3caf6a5e9561836bf7babcfe9b9d2517e8")
    ui = helper.ui
    ui.package = SimpleNamespace(kit=distribution.kit, MANIFESTS=tools.MANIFESTS)
    ui._report = lambda *args: dict(original.ui._report(*args), release=RELEASE)
    layouts = rejects = profiles = extra = 0
    images, errors = {}, []
    with TemporaryDirectory(prefix="ag-school-lab-") as tmp:
        root = Path(tmp).resolve()
        (root / "tool/lab").mkdir(parents=True)
        for name, data in zip(PAGES, pages, strict=True):
            (root / name).write_bytes(data)
        start, wizard = [(root / name).as_uri() for name in PAGES]
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            for edition, target in product(ui.EDITIONS, ui.TARGETS):
                ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                          viewport=helper.VIEW, reduced_motion="reduce", locale="ko-KR")
                ctx.set_default_timeout(4500)
                ctx.on("request", lambda r: errors.append("request")
                       if r.url not in (start, wizard) and not r.url.startswith("blob:") else None)
                ctx.on("weberror", lambda _: errors.append("weberror"))
                ctx.on("console", lambda m: errors.append("console") if m.type == "error" else None)
                page = ctx.new_page()
                page.on("websocket", lambda _: errors.append("websocket"))
                try:
                    n, bad, expanded = _flow(page, helper, start, wizard, edition, target, images)
                    assert not ctx.cookies() and not ctx.storage_state()["origins"]
                    assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                        !(await indexedDB.databases()).length && (!globalThis.caches || !(await caches.keys()).length)""")
                finally:
                    ctx.close()
                assert not errors, errors
                layouts += n
                rejects += bad
                extra += expanded
                profiles += 1
    assert not os.path.lexists(tmp) and profiles == 6 and extra == 2 and set(images) == IMAGES
    if screens:
        assert screens.resolve() == screens
        screens.mkdir(mode=0o700)
        for name, body in images.items():
            with (screens / name).open("xb") as out:
                out.write(body)
    return dict(chrome=version, passed=True, editions=list(ui.EDITIONS), targets=list(ui.TARGETS),
                widths=list(ui.WIDTHS), themes=list(helper.THEMES), layouts=layouts, complete_flows=profiles,
                cancelled_rejected=profiles, replaced_rejected=profiles, old_receipt_rejected=profiles,
                mismatched_dispatch_rejected=profiles, earlier_status_rejected=profiles,
                worksheet_rejections=rejects, worksheet_resumed=profiles, worksheet_resume_simulated_minutes=46,
                incomplete_blocked=profiles, prior_ticket_rejected=profiles, old_report_rejected=profiles,
                expired_sessions=extra, expired_diagnostics=extra, duplicate_seat_rejected=extra,
                repeat_exports_identical=profiles, external_requests=0, browser_errors=0,
                client_storage_empty=True, print_checked=True, keyboard_checked=True, temporary_removed=True,
                screenshots={n: sha256(b).hexdigest() for n, b in images.items()} if screens else {})


def verify(proof):
    raw = _read(ASSETS / "screen.json", 8192)
    assert sha256(raw).hexdigest() == SCREEN
    result = json.loads(raw)
    assert all(result[k] == v for k, v in proof.items())
    assert result["passed"] is True and result["complete_flows"] == 6 and set(result["screenshots"]) == IMAGES
    for name, pin in result["screenshots"].items():
        assert sha256(_read(ASSETS / name, 2 << 20)).hexdigest() == pin
    return result


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    actions = cli.add_mutually_exclusive_group()
    actions.add_argument("--screens", type=_cli_path, help="Save PNGs and screen.json in a new directory.")
    actions.add_argument("--verify", action="store_true", help="Compare saved results without starting Chrome.")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode):
        cli.error("Use Python 3.12 -IB with assertions enabled.")
    os.umask(0o077)
    if args.screens:
        assert not args.screens.is_relative_to(args.media) and not os.path.lexists(args.screens)
    pages, proof = sources(args.media)
    result = verify(proof) if args.verify else dict(proof, **run(pages, args.screens))
    encoded = json.dumps(result, sort_keys=True, indent=2)
    if args.screens:
        with (args.screens / "screen.json").open("xb") as out:
            out.write((encoded + "\n").encode())
    print(encoded)
