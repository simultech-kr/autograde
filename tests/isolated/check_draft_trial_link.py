"""Read-only comparison of Ubuntu field data with operator selections in Chrome."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_fast_classroom_room, build_draft_room, build_quiz_room, build_recovery_room, field_briefing
from scripts.classroom_transfer_policy import TRANSFER
from scripts import build_portal_room


ROOMS = {41: build_draft_room, 44: build_quiz_room, 45: build_recovery_room, 46: build_fast_classroom_room}


def choose(page, data):
    raw = data if isinstance(data, bytes) else json.dumps(data, separators=(",", ":")).encode()
    page.locator("#trial-file").set_input_files({"name": "report.json", "mimeType": "application/json", "buffer": raw})


def mutate(data, *path, value):
    result = json.loads(json.dumps(data))
    dest = result
    for key in path[:-1]:
        dest = dest[key]
    dest[path[-1]] = value
    return result


def verify(page, record, target):
    edition, _, workers = field_briefing.identity(record, target=target)
    page.locator("#edition").select_option(edition)
    page.locator("#workers").select_option(str(workers))
    chosen = page.locator("#command").text_content()
    choose(page, record)
    expect(page.locator("#trial-message")).to_contain_text("모의 제출 40건")
    report = page.locator("#trial-results")
    expect(report).to_be_visible()
    metrics = record["runs"][0]["web_capacity"]
    for wave in ("first", "final"):
        expect(report.locator("#trial-" + wave)).to_have_text(f"점수 {metrics[wave + '_visible_seconds']['max']:.3f}초")
        expect(report.locator("#trial-" + wave + "-receipt")).to_have_text(
            f"접수 최장 {metrics[wave + '_receipt_seconds']['max']:.3f}초")
    assert chosen == page.locator("#command").text_content()
    assert set(page.locator("#field select").evaluate_all("els => els.map(el=>el.value)")) == {"pending"}
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def compare(page, record, extra, target):
    verify(page, record, target)
    command = page.locator("#command").inner_text()
    pair = page.locator("#trial-pair")
    summary = page.locator("#trial-comparison")
    def add(data):
        page.locator("#trial-other-file").set_input_files(
            {"name": "report.json", "mimeType": "application/json", "buffer": json.dumps(data).encode()})
    for invalid in (record, {**extra, "python": "3.12.999"},
                    {**extra, "production_approved": True}, {**extra, "kit_sha256": "a" * 64}):
        add(invalid)
        expect(summary).to_have_class("error")
        expect(pair).to_be_hidden()
        expect(page.locator("#trial-results")).to_be_visible()
    add(extra)
    expect(pair).to_be_visible()
    expect(page.locator("#trial-rows th")).to_have_text(["4개", "8개"])
    waits = []
    for index, data in enumerate(sorted([record,extra],key=lambda d:d["runs"][0]["web_capacity"]["workers"])):
        metrics = data["runs"][0]["web_capacity"]
        maxima = [metrics[wave + "_visible_seconds"]["max"] for wave in ("first","final")]
        waits.append(max(maxima))
        expect(page.locator("#trial-rows tr").nth(index).locator("td")).to_have_text([f"{v:.3f}초" for v in maxima])
    direction = "같습니다" if waits[0] == waits[1] else ("짧았습니다" if waits[0] > waits[1] else "길었습니다")
    expect(page.locator("#trial-difference")).to_contain_text(direction)
    assert page.locator("#command").inner_text() == command
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def negative(page, record, target):
    edition, _, workers = field_briefing.identity(record, target=target)
    verify(page, record, target)
    check = page.locator("#field select").first
    check.select_option("fail")
    button = page.locator("#trial-clear")
    report = page.locator("#trial-results")
    message = page.locator("#trial-message")
    page.once("dialog", lambda dialog: dialog.dismiss())
    other = "google" if edition == "standard" else "standard"
    page.locator("#edition").select_option(other)
    expect(page.locator("#edition")).to_have_value(edition)
    expect(report).to_be_visible()
    expect(check).to_have_value("fail")
    original = json.dumps(record)
    capacity = ("runs", 0, "web_capacity")
    for wrong in (
        b"", b"!" * 65537, b"\xf0\x80", b"[]", b'{"schema":"autograde.field-review.v1"}',
        ('{"passed":false,' + original[1:]).encode(),
        {**record, "os": "Darwin", "arch": "arm64"},
        {**record, "kit_sha256": TRANSFER[edition]}, {**record, "student_key": "do-not-display"},
        {**record, "kit_sha256": field_briefing.servers(48 if target == 49 else 49)[edition]},
        {**record, "passed": False}, {**record, "production_approved": True},
        {**record, "runner_sha256": "e" * 64}, {**record, "arch": "x86_64"},
        {**record, "started_utc": "2100-01-01T00:00:00Z"},
        mutate(record, *capacity, "workers", value=12-workers),
        mutate(record, *capacity, "portal_results", value=39),
        mutate(record, *capacity, "final_receipt_seconds", "max", value=1199),
        mutate(record, *capacity, "first_visible_seconds", "max", value=0),
    ):
        choose(page, wrong)
        expect(message).to_have_class("error")
        expect(report).to_be_hidden()
        expect(page.locator("#trial-pair")).to_be_hidden()
        expect(page.locator("#trial-first")).to_be_empty()
        expect(button).to_be_hidden()
        expect(check).to_have_value("fail")
        assert "do-not-display" not in message.inner_text()

    # A completed test can still miss the classroom's latency target. Do not
    # conflate it with either a failed import or human approval.
    # Real rehearsals may already exceed 30s. Never lower the maximum
    # below the observed p95 and turn the latency case into invalid data.
    observed = record["runs"][0]["web_capacity"]["final_visible_seconds"]["max"]
    slow = mutate(record, *capacity, "final_visible_seconds", "max", value=max(observed, 30.001))
    choose(page, slow)
    expect(page.locator("#trial-instructions")).to_contain_text("목표를 넘겼습니다")
    expect(check).to_have_value("fail")
    button.click()
    expect(report).to_be_hidden()
    expect(check).to_have_value("fail")
    check.select_option("pending")
    choose(page, record)
    expect(report).to_be_visible()
    page.locator("#edition").select_option(other)
    expect(report).to_be_hidden()
    choose(page, record)
    expect(message).to_have_class("error")
    expect(message).to_contain_text("판")
    page.locator("#edition").select_option(edition)
    # Delay reading a valid prior report. Changing the settings must invalidate it.
    page.evaluate("""() => {
       const read=File.prototype.arrayBuffer;
       File.prototype.arrayBuffer=function(){
          File.prototype.arrayBuffer=read;
          return new Promise(resolve=>{window.completeRead=()=>resolve(read.call(this));});
       }
    }""")
    choose(page, record)
    page.locator("#workers").select_option(str(12-workers))
    page.evaluate("async () => {await window.completeRead();await new Promise(r=>requestAnimationFrame(r))}")
    expect(report).to_be_hidden()
    expect(message).to_contain_text("조건이 바뀌었습니다")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def check(pages, records, output, eight=None, *, target=41):
    errors = []
    output.mkdir(mode=0o700, parents=True)
    with sync_playwright() as pw, pw.chromium.launch(
        channel="chrome", chromium_sandbox=True
    ) as browser, browser.new_context(offline=True, service_workers="block", locale="ko-KR") as ctx:
        allowed = {path.as_uri() for path in pages}
        ctx.on("request", lambda req: errors.append("network") if req.url not in allowed else None)
        ctx.on("weberror", lambda e: errors.append(str(e.error)[:120]))
        ctx.on("console", lambda m: errors.append(m.text[:120]) if m.type == "error" else None)
        for index, path in enumerate(pages):
            page = ctx.new_page()
            page.set_default_timeout(5000)
            page.goto(path.as_uri())
            for width, theme in [(1280, "light"), (320, "dark")]:
                page.set_viewport_size({"width": width, "height": 850})
                page.emulate_media(color_scheme=theme)
                for record in records:
                    verify(page, record, target)
                if not index:
                    page.locator("section[aria-labelledby=results-title]").screenshot(path=output/f"trial-{width}.png")
                if eight:
                    for row in records:
                        peer = eight[field_briefing.identity(row, target=target)[0]]
                        compare(page, peer, row, target)
                        compare(page, row, peer, target)
                        if not index and row is records[-2]:
                            page.locator("#trial-other").screenshot(path=output/f"compare-{width}.png")
                else:
                    # UI fixtures only, not recorded as additional measured times.
                    compare(page, records[0], mutate(records[0], "runs", 0, "web_capacity", "workers", value=8), target)
                negative(page, records[0], target)
            page.close()
            assert not errors, errors
        assert not ctx.cookies()
        print("OK · report upload for", len(records), "records · 2 widths ·", len(pages), "pages")


if __name__ == "__main__":
    cli = ArgumentParser()
    cli.add_argument("--folder", type=Path, required=True)
    cli.add_argument("--records", type=Path, action="append", required=True)
    cli.add_argument("--screens", type=Path, required=True)
    cli.add_argument("--eight", type=Path, help="Additional observed worker-8 reports, not baseline samples")
    cli.add_argument("--target", type=int, choices=(*ROOMS, *build_portal_room.TARGETS), default=41)
    args = cli.parse_args()
    target = args.target
    if not __debug__:
        cli.error("Enable assertions")
    if target in build_portal_room.TARGETS:
        name = build_portal_room.TARGETS[target][0].name
        records = build_portal_room.load_measurements(args.records, target=target)
    else:
        name = ROOMS[target].NAME
        records = ROOMS[target].load_measurements(args.records)
    folder = args.folder.resolve(strict=True)
    archive = folder / (name + ".zip")
    with TemporaryDirectory() as tmp, ZipFile(archive) as package:
        entry = Path(tmp).resolve() / "START.html"
        entry.write_bytes(package.read(name + "/START.html"))
        landing = folder / "START.html"
        with archive.open("rb") as stream:
            assert file_digest(stream, "sha256").hexdigest() in landing.read_text(encoding="utf-8")
        extra = None
        if args.eight:
            extra = {}
            for edition in ("standard","google"):
                report = json.loads((args.eight / edition / "report.json").read_bytes())
                assert field_briefing.identity(report, target=target) == (edition, "aarch64", 8)
                extra[edition] = report
        check([landing, entry], records, args.screens, extra, target=target)
