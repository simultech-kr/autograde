"""Offline Chrome replay of the two saved Mac lab runs. No server or seat is started."""
from argparse import ArgumentParser
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from check_service_lab_ui import CURRENT, SCHOOL, PINS, distribution, kit, lab, sources
from scripts.qa_files import _cli_path, _read

ASSETS = ROOT / "docs/testing/assets/grade227"
PINS_LIVE = {
    "standard": "cbd46a0932069257452c03a50adc9195ace164dbe03d688a8ea73ce047f39e5a",
    "google": "866ee43ec7513b2f71ee76d018014c8b18820ca56bccbf2c5071fa873b868cdb",
}
SUMMARY = "2f3705eeddb07159c2a1749d4822f272b7084fc6fd75657911f75deb9d29f463"


def fixtures():
    result = {}
    for edition, pin in PINS_LIVE.items():
        raw = _read(ASSETS / "live" / (edition + ".json"), 32 << 10)
        assert sha256(raw).hexdigest() == pin
        record = json.loads(raw)
        assert record["synthetic"] and record["passed"] and record["stopped"] and record["fixtures_normalized"]
        assert record["local_https"] and record["local_docker"] and record["tls_failure_and_recovery"]
        assert record["physical_seats"] is record["production_approved"] is False
        assert record["archive_sha256"] == kit.release.INSTALLERS[edition, 2]
        assert record["lab_sha256"] == lab.PINS["Lab.pyz"] and record["seat_sha256"] == lab.PINS["Seat.pyz"]
        assert record["python_validation"] == [100, 0] and record["readiness_passed"] == 7
        data = record["fixtures"]
        report, ops = data["report"], data["operations"]
        assert report["edition"] == edition and report["target"] == "macos-arm64" and report["release"] == CURRENT
        assert report["ok"] is True and ops["installation"]["fingerprint"] == lab.MANIFESTS[edition][:16]
        assert data["tls"]["ok"] is False and data["A"]["ok"] is data["B"]["ok"] is True
        assert all(data[k]["room"] == report["room"] for k in ("A", "B", "tls"))
        assert all(value == "tls" for value in data["tls"]["checks"].values())
        assert all(data[k]["checked_at"] == report["checked_at"] for k in ("A", "B", "tls"))
        assert ops["readiness"]["checked_at"] == report["checked_at"]
        result[edition] = data
    return result


def scenario(page, media, start, evidence, edition):
    from playwright.sync_api import expect
    from tests.isolated.check_deadlines_lab_ui import download, ui

    data = evidence[edition]
    other = evidence["google" if edition == "standard" else "standard"]
    # The sanitized captures already share a fixed date. Simulate that date in the
    # browser so no measurement or checked_at timestamp needs to be rewritten.
    at = data["report"]["checked_at"]
    page.clock.set_fixed_time(datetime.fromisoformat(at))
    page.goto(start)
    q = page.locator
    status = dict(schema="autograde.dispatch-status.v1", dispatch_sha256=sha256(b"synthetic").hexdigest(),
                  request_sha256=sha256(b"synthetic-request").hexdigest(), state="active", issued_at=at)
    receipt = dict(schema="autograde.school-receipt.v1", ok=True, release=SCHOOL, verified_signatures=3,
                   recipient_matched=True, receiver_sha256=distribution.PIN, dispatch_sha256=status["dispatch_sha256"],
                   issued_at=at, runner_image=distribution.kit.school_grader.IMAGES["arm64"],
                   prepared_server_files=505 if edition == "standard" else 506, verified_files=11,
                   target="macos-arm64", edition=edition, action="prepare", **distribution.receipt.FLAGS)
    ui.files(page, "statusIn", status, pretty=True)
    ui.files(page, "receiptIn", receipt, pretty=True)
    q("#kit").set_input_files(media / (kit.name(edition) + ".zip"))
    expect(q("#prepare")).to_be_enabled()
    q("#prepare").click()
    tasks = q("#practice input[type=checkbox]")
    expected = 17 + int(edition == "google")
    expect(tasks).to_have_count(expected)
    for box in tasks.all():
        box.check()
    q("#lessonNext").click()
    cmd = q("#serverCmd code").text_content()
    assert "--expect " + edition + " --target macos-arm64" in cmd
    ticket, = ui.TICKET.findall(cmd)
    # Only report.ticket needs binding to this new browser visit.
    ui.files(page, "reportIn", data["report"], good=False)
    expect(q("#goSeats")).to_be_disabled()
    ui.files(page, "reportIn", dict(data["report"], ticket=ticket))
    expect(q("#serverState")).to_contain_text("HTTPS 8/8")
    q("#goSeats").click()
    for label in ("A", "B"):
        assert q("#cmd" + label + " code").text_content() == (
            f"python3.12 -ISB Seat.pyz {label} --match " + data[label]["room"])
    ui.files(page, "inA", data["A"])
    ui.files(page, "inB", data["tls"], good=False)
    expect(q("#inB p")).to_contain_text("인증서")
    expect(q("#goReview")).to_be_disabled()
    ui.files(page, "inB", data["B"])
    q("#goReview").click()
    for box in q("#manual input").all():
        box.check()
    q("#begin").click()
    approval = q("#approvals input")
    expect(approval).to_have_count(2)
    ui.files(page, "opsIn", other["operations"], good=False)
    expect(q("#opsIn p")).to_contain_text("지문")
    expect(approval.first).to_be_disabled()
    expect(q("#download")).to_be_disabled()
    ui.files(page, "opsIn", data["operations"])
    expect(q("#opsIn p")).to_contain_text("7/7")
    expect(approval.first).to_be_enabled()
    expect(approval.last).to_be_disabled()
    approval.first.check()
    expect(approval.last).to_be_enabled()
    expect(q("#download")).to_be_disabled()
    approval.last.check()
    expect(q("#download")).to_be_enabled()
    approval.first.uncheck()
    expect(approval.last).not_to_be_checked()
    expect(q("#download")).to_be_disabled()
    approval.first.check()
    approval.last.check()
    raw = download(page, "#download")
    row = json.loads(raw)
    assert row["schema"] == "autograde.service-review.v1"
    assert row["edition"] == edition and row["source_release"] == SCHOOL and row["release"] == CURRENT
    assert row["production_approved"] is row["redistribution_approved"] is False
    assert row["kit_sha256"] == PINS[edition] and row["ticket"] == ticket and row["room"] == data["report"]["room"]
    assert row["target"] == "macos-arm64" and row["server_at"] == at
    assert row["seats"] == [data["A"], data["B"]] and len(row["manual"]) == expected + 4
    assert set(row["server_routes"]) == set(data["A"]["checks"]) == set(data["B"]["checks"])
    keys = {x["id"] for x in data["operations"]["readiness"]["checks"]}
    assert set(row["operations"]) == keys and len(keys) == 7
    assert datetime.fromisoformat(row["readiness_at"]) == datetime.fromisoformat(at)
    assert raw == download(page, "#again")
    expect(q("#summary")).to_contain_text(SCHOOL + " → " + CURRENT)
    page.emulate_media(media="print")
    expect(q("#summary")).to_be_visible()
    page.emulate_media(media="screen")
    image = None
    if edition == "google":
        page.set_viewport_size(dict(width=1280, height=page.evaluate("document.documentElement.scrollHeight + 2")))
        page.evaluate("window.scrollTo(0,0)")
        expect(q("footer")).to_be_in_viewport(ratio=1)
        page.mouse.move(0, 0)
        image = page.screenshot(animations="disabled")
    assert not page.context.cookies() and not page.context.storage_state()["origins"]
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    return dict(readiness=len(keys), packages=data["report"]["present"], checks_per_seat=len(row["server_routes"]),
                manual_checks_simulated=len(row["manual"]), wrong_diagnostic_rejected=True, old_ticket_rejected=True,
                tls_error_blocked=True, recovered=True, approvals_ordered=True, withdrawal_invalidated=True,
                final_saved=True, exported_seats_equal=True, repeat_download_equal=True, print_checked=True), image


def run(media, blob, evidence, screens):
    from playwright.sync_api import sync_playwright

    events, flows = [], {}
    with TemporaryDirectory(prefix="ag-live-ui-") as tmp:
        path = Path(tmp).resolve() / "START.html"
        with ZipFile(BytesIO(blob)) as z:
            path.write_bytes(z.read("lab/START.html"))
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            for edition in PINS_LIVE:
                ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                          viewport=dict(width=1280, height=960), reduced_motion="reduce",
                                          locale="ko-KR", timezone_id="Asia/Seoul")
                ctx.set_default_timeout(4000)
                ctx.on("request", lambda r: events.append("external")
                       if r.url != path.as_uri() and not r.url.startswith("blob:") else None)
                ctx.on("weberror", lambda _: events.append("error"))
                ctx.on("console", lambda m: events.append("console") if m.type == "error" else None)
                page = ctx.new_page()
                page.on("websocket", lambda _: events.append("socket"))
                try:
                    flows[edition], image = scenario(page, media, path.as_uri(), evidence, edition)
                finally:
                    ctx.close()
    assert not events and not os.path.lexists(tmp)
    if screens:
        assert screens.resolve() == screens and not screens.is_relative_to(media)
        screens.mkdir(mode=0o700)
        with (screens / "complete.png").open("xb") as dest:
            dest.write(image)
    return dict(chrome=version, fields_rebound=["report.ticket"], browser_clock="fixture",
                school_receipts="simulated", fresh_installation_replay=True, field_measurements_normalized=True,
                flows=flows, browser_errors=0, external_requests=0, browser_storage_empty=True,
                scratch_removed=True, screenshot_sha256=sha256(image).hexdigest() if screens else None)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--screens", type=_cli_path)
    opts = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode):
        parser.error("Use Python 3.12 -IB with assertions enabled.")
    os.umask(0o077)
    blob, proof = sources(opts.media)
    data = fixtures()
    proof["live"] = PINS_LIVE
    if opts.verify:
        raw = _read(ASSETS / "replay/summary.json", 8192)
        assert sha256(raw).hexdigest() == SUMMARY
        proof_saved = json.loads(raw)
        assert all(proof_saved[key] == value for key, value in proof.items())
        assert sha256(_read(ASSETS / "replay/complete.png", 2 << 20)).hexdigest() == proof_saved["screenshot_sha256"]
    else:
        proof_saved = dict(proof, **run(opts.media, blob, data, opts.screens))
    print(json.dumps(proof_saved, sort_keys=True))
