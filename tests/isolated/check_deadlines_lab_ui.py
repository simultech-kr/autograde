"""Rehearse the published school ZIP in offline Chrome. All operator input is synthetic."""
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

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from scripts import build_deadlines_lab as lab, build_deadlines_site as site
from scripts.build_gradebook_delivery import _private
from scripts.deadlines_school import distribution
from scripts.qa_files import _cli_path, _read
from tests.isolated import check_classroom_accept_ui as prior

ui = _private(prior, "c425deba921d9517dd2a26def354348a3d0de5d9f6c4eb9fba234f5dc0cc9ef1")
ui.package = SimpleNamespace(kit=distribution.kit, MANIFESTS=site.MANIFESTS)
ui._report = lambda *args: dict(prior._report(*args), release=site.VERSION)
THEMES = ("light", "dark")
VIEW = {"width": 1280, "height": 960}


def layouts(page):
    """Measure visible controls and the page at both sides of the responsive breakpoint."""
    for width, theme in product(ui.WIDTHS, THEMES):
        page.set_viewport_size(dict(VIEW, width=width))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("""theme => matchMedia('(prefers-color-scheme: ' + theme + ')').matches &&
            document.documentElement.scrollWidth <= innerWidth &&
            [...document.querySelectorAll('a,button,select,label,article,li,section')].every(node => {
              const box = node.getBoundingClientRect();
              return !box.width || (box.left >= -1 && box.right <= innerWidth+1 && node.scrollWidth <= node.clientWidth+1);
            })""", theme), (width, theme, page.locator("h1").text_content())
    page.set_viewport_size(VIEW)
    page.emulate_media(color_scheme="light")
    ui.layout(page)
    return len(ui.WIDTHS) * len(THEMES)


def order(page, edition, target, extra):
    status = dict(schema="autograde.dispatch-status.v1", dispatch_sha256=sha256(b"demo-dispatch").hexdigest(),
                  request_sha256=sha256(b"demo-request").hexdigest(),
                  state="active", issued_at=ui._time())
    receipt = dict(schema="autograde.school-receipt.v1", ok=True, release=site.VERSION, verified_signatures=3,
                   recipient_matched=True, receiver_sha256=distribution.PIN, dispatch_sha256=status["dispatch_sha256"],
                   issued_at=status["issued_at"], runner_image=distribution.kit.school_grader.IMAGES[target.split("-")[1]],
                   prepared_server_files=505 if edition == "standard" else 506, verified_files=11,
                   target=target, edition=edition, action="prepare", **distribution.receipt.FLAGS)
    if extra:
        for state in ("cancelled", "replaced"):
            ui.files(page, "statusIn", dict(status, state=state), pretty=True, good=False)
        for change in (dict(production_approved=True), dict(release=distribution.PREVIOUS),
                       dict(receiver_sha256=prior.package.intake.bundle.PIN),
                       dict(prepared_server_files=receipt["prepared_server_files"] - 2)):
            ui.files(page, "receiptIn", dict(receipt, **change), pretty=True, good=False)
        ui.files(page, "statusIn", dict(status, dispatch_sha256="f"*64), pretty=True)
        ui.files(page, "receiptIn", receipt, pretty=True)
        expect(page.locator("#prepare")).to_be_disabled()
        expect(page.locator("#matched")).to_contain_text("다릅니다")
    ui.files(page, "statusIn", status, pretty=True)
    ui.files(page, "receiptIn", receipt, pretty=True)
    page.locator("#prepare").press("Enter")
    expect(page.locator("#lesson")).to_be_visible()
    return status, receipt


def download(page, selector):
    with page.expect_download() as event:
        page.locator(selector).click()
    body = event.value.path().read_bytes()
    event.value.delete()
    assert not any(term in body.decode() for term in ui.PRIVATE)
    return body


def shot(page):
    page.evaluate("window.scrollTo(0,0)")
    return page.screenshot(full_page=True, animations="disabled")


def practice(page, edition, target, images, extra):
    status, receipt = order(page, edition, target, extra)
    items = page.locator("#practice input[type=checkbox]")
    count = 14 if edition == "standard" else 15
    expect(items).to_have_count(count)
    labels = page.locator("#practice label b").all_text_contents()
    assert len(set(labels)) == count and all(task in labels for task, _ in site.TASKS)
    expect(page.locator("#practice")).to_contain_text("45분")
    assert ("Google 연동" in page.locator("#practice").inner_text()) == (edition == "google")
    expect(page.locator("#saveLesson")).to_be_disabled()
    expect(page.locator("#saveLessonBottom")).to_be_disabled()
    expect(page.locator("#lessonNext")).to_be_enabled()
    items.first.press("Space")
    draft = download(page, "#saveLesson")
    sheet = json.loads(draft)
    assert sheet["schema"] == "autograde.classroom-practice.v1"
    for field in ("edition", "target", "release", "dispatch_sha256"):
        assert sheet[field] == receipt[field]
    assert sheet["request_sha256"] == status["request_sha256"]
    assert sheet["production_approved"] is sheet["redistribution_approved"] is False
    assert sheet["completed"] == ["publisher"] and not sheet.get("complete")
    assert not {"seats", "operations", "ticket", "room", "readiness_at"} & sheet.keys()

    # Resume from a closed page. The prior step must not persist in browser storage.
    page.reload()
    order(page, edition, target, False)
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    expect(page.locator("#practice input:checked")).to_have_count(0)
    items.nth(1).check()
    rejects = (
        dict(request_sha256="e"*64), dict(dispatch_sha256="e"*64),
        dict(edition="standard" if edition == "google" else "google"),
        dict(target=ui.TARGETS[(ui.TARGETS.index(target)+1) % len(ui.TARGETS)]),
        dict(schema="autograde.classroom-review.v2"), dict(release=distribution.PREVIOUS),
        dict(production_approved=True), dict(redistribution_approved=True),
        dict(completed=sheet["completed"] * 2), dict(completed=["unknown"]), dict(seats=[]),
        dict(completed=[]), dict(saved="2020-01-01T01:00:00.000Z"), dict(saved="bad"),
        dict(saved=page.evaluate("new Date(Date.now()+360000).toISOString()")),
    )
    for change in rejects:
        data = (json.dumps(dict(sheet, **change), indent=2, ensure_ascii=False)+"\n").encode()
        ui.files(page, "lessonIn", data, good=False)
        expect(page.locator("#practice input:checked")).to_have_count(1)
        expect(items.nth(1)).to_be_checked()
    # The untimed work can span both students' separate deadlines.
    page.clock.fast_forward(46*60_000)
    ui.files(page, "lessonIn", draft)
    expect(page.locator("#lessonIn p")).to_contain_text("설정")
    expect(page.locator("#practice input:checked")).to_have_count(2)
    page.clock.set_system_time(datetime.now().astimezone())
    expect(items.first).to_be_checked()
    expect(items.nth(1)).to_be_checked()
    remaining = page.locator("#remainingTasks")
    remaining.press("Enter")
    expect(remaining).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#practice input:visible")).to_have_count(count-2)
    remaining.press("Space")
    expect(page.locator("#practice input:visible")).to_have_count(count)
    if extra:
        page.locator("#lessonBack").click()
        expect(page.locator("#prepare")).to_be_disabled()
        order(page, edition, target, False)
        expect(page.locator("#practice input:checked")).to_have_count(0)
        ui.files(page, "lessonIn", draft)
        items.nth(1).check()
    # A connectivity-only run is useful but cannot finish the school review.
    page.locator("#lessonNext").click()
    step = page.locator("#steps li").nth(1)
    assert "done" not in (step.get_attribute("class") or "").split()
    expect(step).to_contain_text("미확인")
    preliminary = ui.server(page, edition, target, extra)
    ui.stations(page, preliminary, False, None)
    expect(step).to_contain_text("미확인")
    verify_operations(page, edition, False)
    expect(page.locator("#download")).to_be_disabled()
    expect(page.locator("#verdict")).to_contain_text("미확인")
    page.locator("#editLesson").click()
    expect(page.locator("#practice input:checked")).to_have_count(2)
    for i in range(2, count):
        items.nth(i).check()
        if i == 5 and "lesson" not in images:
            page.locator("#lesson h2").click()
            page.mouse.move(0, 0)
            images["lesson"] = shot(page)
    full = download(page, "#saveLessonBottom")
    completed = json.loads(full)
    assert completed["schema"] == sheet["schema"] and len(completed["completed"]) == count
    assert not completed.get("complete") and not completed["production_approved"]
    assert completed["completed"][7:11] == ["extension", "due", "scores", "restart"]
    assert ("google" in completed["completed"]) == (edition == "google")
    items.last.uncheck()
    ui.files(page, "lessonIn", full)
    expect(page.locator("#practice input:checked")).to_have_count(count)
    page.locator("#lessonNext").click()
    assert "done" in (step.get_attribute("class") or "").split()
    expect(step).not_to_contain_text("미확인")
    assert ui.TICKET.findall(page.locator("#serverCmd").text_content()) != [preliminary["ticket"]]
    ui.files(page, "reportIn", preliminary, good=False)
    expect(page.locator("#goSeats")).to_be_disabled()
    return labels, len(rejects)


def verify_operations(page, edition, extra):
    save = page.locator("#download")
    manual = page.locator("#manual input")
    expect(manual).to_have_count(2)
    for box in manual.all():
        box.check()
    expect(save).to_be_disabled()
    page.locator("#begin").click()
    approval = page.locator("#approvals input")
    expect(approval).to_have_count(2)
    if extra:
        for failure in ("before", "edition", "image"):
            ui.diagnose(page, edition, failure)
            expect(approval.first).to_be_disabled()
        ui.diagnose(page, edition)
        approval.first.check()
        approval.last.check()
        expect(save).to_be_enabled()
        page.clock.fast_forward(301000)
        expect(save).to_be_disabled()
        expect(approval.first).not_to_be_checked()
        page.locator("#begin").click()
    ui.diagnose(page, edition)
    expect(approval.last).to_be_disabled()
    approval.first.check()
    approval.last.check()


def complete(page, edition, target, labels, report):
    record = json.loads(download(page, "#download"))
    assert record["schema"] == "autograde.classroom-review.v2"
    assert record["edition"] == edition and record["target"] == target and record["release"] == site.VERSION
    assert record["ticket"] == report["ticket"] and record["room"] == report["room"]
    assert record["production_approved"] is record["redistribution_approved"] is False
    assert [seat["seat"] for seat in record["seats"]] == ["A", "B"]
    assert len(record["operations"]) == 7 and set(record["server_routes"]) == set(ui.PATHS)
    assert set(labels) <= set(record["manual"]) and len(set(record["manual"])) == len(labels)+4
    assert json.loads(download(page, "#again")) == record
    page.emulate_media(media="print")
    expect(page.locator("#summary")).to_be_visible()
    page.emulate_media(media="screen")
    count = layouts(page)
    page.locator("#back").click()
    expect(page.locator("h1")).to_have_text("학교 설치 준비와 인수 점검")
    return count


def scenario(page, start, edition, target, images, extra):
    page.on("dialog", lambda dialog: dialog.accept())
    page.clock.install()
    page.goto(start)
    count = layouts(page)
    page.get_by_role("link", name="실습실 인수 점검 열기").click()
    count += layouts(page)
    labels, rejects = practice(page, edition, target, images, extra)
    page.locator("#orderAgain").click()
    count += layouts(page)
    page.locator("#lessonNext").click()
    ticket, = ui.TICKET.findall(page.locator("#serverCmd code").text_content())
    old = dict(prior._report(ticket, edition, "ubuntu"), room="a"*64, target=target)
    ui.files(page, "reportIn", old, good=False)
    expect(page.locator("#goSeats")).to_be_disabled()
    count += layouts(page)

    def current_report():
        number, = ui.TICKET.findall(page.locator("#serverCmd code").text_content())
        command = dict(ui._report(number, edition, "ubuntu"), target=target,
                       room=sha256(("demo-room-" + number).encode("ascii")).hexdigest())
        ui.files(page, "reportIn", command)
        page.locator("#goSeats").click()
        return command

    report = current_report()
    if extra:
        page.clock.fast_forward(901000)
        expect(page.locator("#expired")).to_be_visible()
        if edition == "standard":
            page.locator("#restart").click()
        else:
            page.locator("#returnPractice").click()
            expect(page.locator("#practice input:checked")).to_have_count(len(labels))
            page.locator("#lessonNext").click()
        assert ui.TICKET.findall(page.locator("#serverCmd").text_content()) != [report["ticket"]]
        page.clock.set_system_time(datetime.now().astimezone())
        report = current_report()
    count += layouts(page)
    if "seats" not in images:
        page.emulate_media(color_scheme="dark")
        with TemporaryDirectory(prefix="ag-qa-seats-") as tmp:
            image = Path(tmp) / "checks.png"
            ui.stations(page, report, extra, image)
            images["seats"] = image.read_bytes()
        assert not os.path.lexists(tmp)
        page.emulate_media(color_scheme="light")
    else:
        ui.stations(page, report, extra, None)
    count += layouts(page)
    verify_operations(page, edition, extra)
    count += complete(page, edition, target, labels, report)
    return count, rejects


def check(media, screenshots):
    if not __debug__:
        raise ValueError("Assertions are required.")
    if screenshots:
        assert screenshots.resolve(strict=True) == screenshots and not screenshots.is_relative_to(media)
        assert not any(os.path.lexists(screenshots / (name+".png")) for name in ("lesson", "seats"))
    kit = media / ("Autograde-School-Lab-" + site.VERSION + ".zip")
    meta = lab.build(media, kit, check=True)
    data = _read(kit, 1 << 20)
    assert meta["zip_sha256"] == sha256(data).hexdigest()
    images, events = {}, []
    count = profiles = rejects = 0
    with TemporaryDirectory(prefix="ag-deadlines-lab-") as tmp:
        root = Path(tmp).resolve()
        with ZipFile(BytesIO(data)) as z:
            for name in ("tool/START.html", "tool/lab/START.html"):
                z.extract(name, root)
        start, wizard = [(root / key).as_uri() for key in ("tool/START.html", "tool/lab/START.html")]
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            for edition, target in product(ui.EDITIONS, ui.TARGETS):
                context = browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                              viewport=VIEW, reduced_motion="reduce", locale="ko-KR")
                context.set_default_timeout(4500)
                context.on("request", lambda r: events.append("external")
                           if r.url not in (start, wizard) and not r.url.startswith("blob:") else None)
                context.on("weberror", lambda _: events.append("error"))
                context.on("console", lambda m: events.append("console") if m.type == "error" else None)
                page = context.new_page()
                page.on("websocket", lambda _: events.append("socket"))
                try:
                    n, negative = scenario(page, start, edition, target, images, target == ui.TARGETS[0])
                    assert not context.cookies() and page.evaluate("!localStorage.length && !sessionStorage.length")
                finally:
                    context.close()
                assert not events, events
                count += n
                rejects += negative
                profiles += 1
    assert not os.path.lexists(tmp) and profiles == 6 and len(images) == 2
    if screenshots:
        for name, body in images.items():
            with (screenshots / (name+".png")).open("xb") as f:
                f.write(body)
    return dict(passed=True, chrome=version, release=site.VERSION, zip_sha256=meta["zip_sha256"],
                editions=list(ui.EDITIONS), targets=list(ui.TARGETS), tested_widths=list(ui.WIDTHS), themes=THEMES,
                layouts=count, complete_flows=profiles, synthetic=True, offline=True, physical_seats=False,
                production_approved=False, external_requests=0, browser_errors=0, client_storage_empty=True,
                worksheet_rejections=rejects, worksheet_resumed=profiles, old_report_rejections=profiles,
                temporary_removed=True, incomplete_blocked=profiles, prior_ticket_rejected=profiles,
                unfinished_step_warnings=profiles, worksheet_resume_simulated_minutes=46,
                expired_sessions=2, expired_diagnostics=2, worksheet_merged=profiles,
                screenshots={k: sha256(v).hexdigest() for k, v in images.items()} if screenshots else {})


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--screenshots", type=_cli_path)
    print(json.dumps(check(**vars(parser.parse_args())), indent=2, sort_keys=True))
