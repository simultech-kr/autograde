"""Offline instructor view acceptance. Inputs are synthetic UI fixtures, never class measurements."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import runpy
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_ubuntu_field_4927 as field, field_briefing, ubuntu_arm_field

fresh = runpy.run_path(str(Path(__file__).resolve().parents[1] / "unit/test_publication_field_briefing.py"))["fresh"]


def verify_ui(page, start, html, arch, width, *, fixture=fresh, previous=31, target=38):
    def load(row):
        buf = row if isinstance(row, bytes) else json.dumps(row).encode()
        page.locator("#load").set_input_files({"name": "report.json", "mimeType": "application/json", "buffer": buf})

    def shown():
        expect(page.locator("#results")).to_be_visible()
        expect(page.locator("#print")).to_be_enabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    def denied():
        expect(page.locator("#results")).to_be_hidden()
        expect(page.locator("#print")).to_be_hidden()
        expect(page.locator("#message")).to_have_class("error")
        expect(page.locator("#message")).to_have_text(re.compile(r"\S"))
        expect(page.locator("body")).not_to_contain_text("PRIVATE-STUDENT-MARKER")

    def expect_advice(value):
        expect(page.locator("#advice")).to_have_attribute("data-stage", value)

    good = fixture(arch, "standard", 4)
    alternate = fixture(arch, "google", 8)
    good["runs"][0]["web_capacity"]["first_visible_seconds"] = {"p95": 11, "max": 19}
    old = dict(good, kit_sha256=field_briefing.servers(previous)["standard"])
    other = fixture("amd64" if arch == "arm64" else "arm64", "standard", 4)
    bad = deepcopy(good)
    bad["runs"][0]["web_capacity"]["final_receipt_seconds"] = {"p95": 3, "max": 3}
    # The two embedding paths share one CPU/edition/metrics check. Test data stays in memory.
    for record in [old, other, bad, good]:
        content = html.replace(b'id="examples">[]', b'id="examples">[' + json.dumps(record).encode() + b"]")
        page.goto("about:blank")
        page.set_content(content.decode())
        if record is good:
            shown()
            expect_advice("goal")
        else:
            denied()

    page.goto(start.as_uri())
    expect(page.locator("#results")).to_be_hidden()
    cmd, edition, workers, limit = (page.locator("#" + name) for name in ("command", "edition", "workers", "limit"))
    expect(cmd).to_contain_text(f"ubuntu-{arch}.zip")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    load(good)
    shown()
    if target in (49, 50):
        expect(page.locator("#retry")).to_contain_text("첫 1분 동안은 채점 중이면 1초마다, 그 외에는 3초마다")
        expect(page.locator("#retry")).to_contain_text("1분이 지나면 15초마다")
    expect_advice("goal")
    limit.select_option("15")
    expect_advice("delay")
    expect(page.locator("#next")).to_contain_text("19.000초")
    expect(page.locator("#next")).to_contain_text("8개")
    limit.select_option("30")
    expect_advice("room")
    for item in page.locator("#observations input").all():
        item.check()
    expect_advice("record")
    if width == 1366:
        page.emulate_media(media="print")
        expect(page.locator("#print")).to_be_hidden()
        assert re.search(rb"/Type /Page\b", page.pdf(prefer_css_page_size=True))
        page.emulate_media(media="screen")
        for wrong in (old, other, bad, alternate, dict(good, runner_sha256=field.prep.RUNNER),
                      dict(good, private="PRIVATE-STUDENT-MARKER"), b"{" + b"x" * 65536,
                      b'{"passed":false,' + json.dumps(good).encode()[1:]):
            load(wrong)
            denied()
            load(good)
            shown()
            expect_advice("room")
        page.evaluate("""() => {
            const read = File.prototype.arrayBuffer;
            File.prototype.arrayBuffer = function () {
                File.prototype.arrayBuffer = read;
                return new Promise(resolve => {
                    window.finish = () => resolve(read.call(this));
                    document.body.dataset.pending='yes';
                });
            }
        }""")
        load(good)
        expect(page.locator("body")).to_have_attribute("data-pending", "yes")
    edition.select_option("google")
    expect(page.locator("#results")).to_be_hidden()
    expect(page.locator("#observations input:checked")).to_have_count(0)
    expect(cmd).to_contain_text("--edition google")
    if width == 1366:
        page.evaluate("window.finish()")
    load(good)
    denied()
    expect(page.locator("#message")).to_contain_text("표준판")
    load(alternate)
    denied()
    expect(page.locator("#message")).to_contain_text("작업자 8개")
    workers.select_option("8")
    expect(cmd).to_contain_text("--workers 8")
    load(alternate)
    shown()
    expect(page.locator("#meta")).to_contain_text("Google 연동판")
    page.locator("#clear").click()
    expect(page.locator("#results")).to_be_hidden()
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def verify_room(folder, target, arch, html):
    """Compare the loose CPU page, both ZIP copies, and prepare.pyz with reviewed input."""
    from scripts import build_portal_room

    release = build_portal_room.TARGETS[target][0]
    name = release.name
    assert (folder / arch / "START.html").read_bytes() == html
    with ZipFile(folder / (name + ".zip")) as outer:
        prefix = f"{name}/{arch}/"
        assert outer.read(prefix + "START.html") == html
        payload = outer.read(prefix + f"{name}-{arch}.zip")
    assert sha256(payload).hexdigest() == release.kits[arch]
    with ZipFile(BytesIO(payload)) as kit:
        assert kit.read("START.html") == html
        with ZipFile(BytesIO(kit.read("prepare.pyz"))) as embedded:
            assert embedded.read("START.html") == html


def check(parent, *, target=38, folder=None):
    if not __debug__:
        raise RuntimeError("Run without Python optimization.")
    previous = {38: 31, 48: 46, 49: 48, 50: 49}[target]

    def fixture(arch, edition, workers):
        row = fresh(arch, edition, workers)
        row["kit_sha256"] = field_briefing.servers(target)[edition]
        row["runner_sha256"] = field.runner_hash(target)
        return row

    with TemporaryDirectory() as tmp, sync_playwright() as p:
        with p.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            for arch in ("amd64", "arm64"):
                pins = ubuntu_arm_field.BUNDLES if arch == "arm64" else None
                html = field_briefing.render(target=target, ubuntu_arm_bundles=pins)
                if folder:
                    verify_room(folder, target, arch, html)
                elif parent:
                    with ZipFile(parent / arch / "field.zip") as kit:
                        assert html == kit.read("START.html")
                        with ZipFile(BytesIO(kit.read("prepare.pyz"))) as sub:
                            assert sub.read("START.html") == html
                start = (Path(tmp) / "START.html").resolve()
                start.write_bytes(html)
                for width, theme in ((1366, "light"), (768, "dark"), (375, "light"), (320, "dark")):
                    errors = []
                    ctx = browser.new_context(viewport={"width": width, "height": 870}, color_scheme=theme, offline=True,
                                              locale="ko-KR", accept_downloads=False, service_workers="block")
                    try:
                        ctx.on("request", lambda r: errors.append("network") if not r.url.startswith("file:") else None)
                        ctx.on("weberror", lambda e: errors.append(str(e.error)))
                        page = ctx.new_page()
                        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                        verify_ui(page, start, html, arch, width, fixture=fixture, previous=previous, target=target)
                        assert not errors and not ctx.cookies(), errors
                        print(f"PASS offline Chrome {browser.version} {arch} {width} {theme} synthetic UI only", flush=True)
                    finally:
                        ctx.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=int, choices=(38, 48, 49, 50), default=38)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--kits", type=Path, help="Optional .38 parent of amd64/field.zip and arm64/field.zip")
    inputs.add_argument("--folder", type=Path, help="Issued .48, .49 or .50 field directory including its ZIP")
    args = parser.parse_args()
    if (args.target != 38) != bool(args.folder):
        parser.error("Use --folder for .48, .49 and .50, or optional --kits for .38")
    check(args.kits, target=args.target, folder=args.folder)
