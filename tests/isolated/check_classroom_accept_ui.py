"""Exercise the offline acceptance wizard with synthetic, short-lived school records."""
import argparse
from datetime import datetime
from itertools import product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "src")]

from scripts.classroom_accept import package
from scripts.classroom_accept.seat import LABELS as PATHS
from tests.isolated.check_inspection_browser import EDITIONS, TICKET, _compact, _report, _time
from tests.unit.test_opening_readiness import example

TARGETS = ("ubuntu-amd64", "ubuntu-arm64", "macos-arm64")
WIDTHS = (320, 390, 680, 681, 1024, 1366)
PRIVATE = ("secret.invalid", "9988776655", "private:", "diagnostic_id", "fingerprint")


def layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not any(value in page.locator("body").inner_text() for value in PRIVATE)


def files(page, element, data, *, pretty=False, good=True):
    raw = data if isinstance(data, bytes) else (package.kit.receipt.encode(data) if pretty else _compact(data).encode())
    area = page.locator("#" + element)
    area.locator("input").set_input_files(dict(name="case.json", mimeType="application/json", buffer=raw))
    expect(area.locator("p")).to_have_attribute("data-tone", "ok" if good else "bad", timeout=1500)


def order(page, edition, target, extra):
    status = dict(schema="autograde.dispatch-status.v1", dispatch_sha256="b"*64, request_sha256="c"*64,
                  state="active", issued_at=_time())
    receipt = dict(schema="autograde.school-receipt.v1", ok=True, release=package.intake.RELEASE,
                   target=target, edition=edition, action="prepare", verified_signatures=3, recipient_matched=True,
                   receiver_sha256=package.intake.bundle.PIN, dispatch_sha256=status["dispatch_sha256"],
                   issued_at=_time(), runner_image=package.kit.school_grader.IMAGES[target.split("-")[1]],
                   prepared_server_files=503 if edition == "standard" else 504, verified_files=11,
                   **package.kit.receipt.FLAGS)
    if extra:
        files(page, "statusIn", dict(status, state="cancelled"), pretty=True, good=False)
        files(page, "receiptIn", dict(receipt, production_approved=True), pretty=True, good=False)
        files(page, "statusIn", dict(status, dispatch_sha256="f"*64), pretty=True)
        files(page, "receiptIn", receipt, pretty=True)
        expect(page.locator("#prepare")).to_be_disabled()
        expect(page.locator("#matched")).to_contain_text("다릅니다")
    files(page, "statusIn", status, pretty=True)
    files(page, "receiptIn", receipt, pretty=True)
    layout(page)
    page.locator("#prepare").click()
    if extra:
        page.once("dialog", lambda d: d.accept())
        page.locator("#orderAgain").click()
        expect(page.locator("#prepare")).to_be_disabled()
        order(page, edition, target, False)


def server(page, edition, target, extra):
    cmd = page.locator("#serverCmd code").text_content()
    ticket, = TICKET.findall(cmd)
    assert f"--expect {edition} --target {target}" in cmd
    report = dict(_report(ticket, edition, "ubuntu"), room="a"*64, target=target)
    layout(page)
    if extra:
        for change in (dict(target=TARGETS[(TARGETS.index(target)+1) % 3]), dict(room=None),
                       dict(ticket="0"*32), dict(checked_at=_time(-16)), dict(scope="local")):
            files(page, "reportIn", dict(report, **change), good=False)
            expect(page.locator("#goSeats")).to_be_disabled()
        failure = dict(report, ok=False, routes="failed", https=["api_route"], room=None)
        files(page, "reportIn", failure, good=False)
        expect(page.locator("#reportIn p")).to_contain_text("IDE 경로")
        files(page, "reportIn", report)
        files(page, "reportIn", b'{"ok":false,' + _compact(report)[1:].encode(), good=False)
        expect(page.locator("#goSeats")).to_be_disabled()
    files(page, "reportIn", report)
    page.locator("#goSeats").click()
    return report


def stations(page, report, extra, screenshot):
    page.locator("#stations select").first.select_option("py -3.12")
    assert page.locator("#cmdA code").text_content() == "py -3.12 -ISB Seat.pyz A --match " + report["room"]
    assert page.locator("#cmdB code").text_content() == "python3.12 -ISB Seat.pyz B --match " + report["room"]
    a = dict(schema="autograde.seat-result.v1", room=report["room"], run="1"*32, seat="A", os="windows",
             checks=dict.fromkeys(PATHS, "ok"), ok=True, production_approved=False, checked_at=_time())
    b = dict(a, seat="B", run="2"*32, os="macos" if extra else "linux")
    files(page, "inA", a)
    if extra:
        for change in (dict(room="d"*64), dict(run=a["run"]), dict(seat="A"),
                       dict(checked_at=_time(-2)), dict(checked_at=_time(2)), dict(checks={}),
                       dict(checks=dict(b["checks"], api="tls"), ok=False)):
            files(page, "inB", dict(b, **change), good=False)
            expect(page.locator("#goReview")).to_be_disabled()
        expect(page.locator("#inB p")).to_contain_text("인증서")
        files(page, "inB", dict(b, checks=dict(b["checks"], next="timeout"), ok=False), good=False)
        expect(page.locator("#inB p")).to_contain_text("지연")
        files(page, "inB", b)
        page.locator("#stations select").last.select_option("python")
        expect(page.locator("#goReview")).to_be_disabled()
        page.locator("#stations select").last.select_option("python3.12")
    page.locator("#inB summary").click()
    page.locator("#inB textarea").fill(_compact(b))
    page.locator("#inB button").click()
    expect(page.locator("#goReview")).to_be_enabled()
    layout(page)
    if screenshot:
        page.evaluate("scrollTo(0,0)")
        with screenshot.open("xb") as out:
            out.write(page.screenshot(full_page=True))
    page.locator("#goReview").click()


def diagnose(page, edition, fail=None):
    data = example()
    data["installation"]["fingerprint"] = "f"*16 if fail == "edition" else package.MANIFESTS[edition][:16]
    observed = page.evaluate("age=>new Date(Date.now()-age).toISOString()", 61000 if fail == "before" else 0)
    data["observed_at"] = data["readiness"]["checked_at"] = observed
    for row in data["readiness"]["checks"]:
        row["checked_at"] = observed
        if row["id"] == "validation" and fail == "image":
            row["reasons"] = ["image_only"]
    files(page, "opsIn", data, good=not fail)


def review(page, edition, target, report, extra):
    layout(page)
    assert ("Google 연동" in page.locator("#manual").inner_text()) == (edition == "google")
    for box in page.locator("#manual input").all():
        box.check()
    save = page.locator("#download")
    expect(save).to_be_disabled()
    page.locator("#begin").click()
    approval = page.locator("#approvals input")
    if extra:
        for failure in ("before", "edition", "image"):
            diagnose(page, edition, failure)
            expect(approval.first).to_be_disabled()
        diagnose(page, edition)
        approval.first.check()
        approval.last.check()
        expect(save).to_be_enabled()
        page.clock.fast_forward(301000)
        expect(save).to_be_disabled()
        expect(approval.first).not_to_be_checked()
        page.locator("#begin").click()
    diagnose(page, edition)
    expect(approval.last).to_be_disabled()
    approval.first.check()
    approval.last.check()
    with page.expect_download() as download:
        save.click()
    raw = download.value.path().read_text()
    assert not any(v in raw for v in PRIVATE)
    record = json.loads(raw)
    assert record["schema"] == "autograde.classroom-review.v1"
    assert record["edition"] == edition and record["target"] == target
    assert record["ticket"] == report["ticket"] and record["room"] == report["room"]
    assert record["production_approved"] is record["redistribution_approved"] is False
    assert [s["seat"] for s in record["seats"]] == ["A", "B"]
    assert len(record["operations"]) == 7 and set(record["server_routes"]) == set(PATHS)
    layout(page)
    page.emulate_media(media="print")
    expect(page.locator("#summary")).to_be_visible()
    page.emulate_media(media="screen")
    page.locator("#back").click()
    expect(page.locator("h1")).to_have_text("학교 설치 준비와 인수 점검")


def check(media, kit, screenshot=None):
    meta = package.build(media, kit, check=True)
    errors = []
    with TemporaryDirectory(prefix="ag-school-lab-") as tmp, sync_playwright() as pw:
        path = Path(tmp).resolve()
        with ZipFile(kit) as z:
            for name in ("tool/START.html", "tool/lab/START.html"):
                z.extract(name, path)
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for i, (edition, target) in enumerate(product(EDITIONS, TARGETS)):
            w = WIDTHS[i]
            page = browser.new_page(viewport=dict(width=w, height=825), color_scheme="dark" if i % 2 else "light")
            page.set_default_timeout(2800)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
            page.route("https://**/*", lambda r: r.abort())
            page.route("http://**/*", lambda r: r.abort())
            page.clock.install()
            page.goto((path / "tool/START.html").as_uri())
            layout(page)
            page.get_by_role("link", name="실습실 인수 점검 열기").click()
            extra = i in (0, 4)
            order(page, edition, target, extra)
            report = server(page, edition, target, extra)
            if extra:
                page.clock.fast_forward(901000)
                expect(page.locator("#expired")).to_be_visible()
                page.locator("#restart").click()
                assert TICKET.findall(page.locator("#serverCmd").text_content()) != [report["ticket"]]
                page.clock.set_system_time(datetime.now().astimezone())
                report = server(page, edition, target, False)
            stations(page, report, extra, screenshot if i == 4 else None)
            review(page, edition, target, report, extra)
            page.close()
            assert not errors, errors
        browser.close()
    assert not path.exists()
    return dict(zip_sha256=meta["zip_sha256"], editions=list(EDITIONS), targets=list(TARGETS),
                tested_widths=list(WIDTHS), complete_flows=6, browser="Chrome", network_requests=0,
                temporary_removed=True, synthetic=True, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--screenshot", type=Path)
    print(json.dumps(check(**vars(parser.parse_args())), indent=2, sort_keys=True))
