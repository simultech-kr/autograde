"""Exercise the offline package review against all three delivery ZIPs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright


NATIVE = {
    "mac": ("@next/swc-darwin-arm64", "@img/sharp-libvips-darwin-arm64"),
    "linux-arm64": ("@next/swc-linux-arm64-gnu", "@img/sharp-libvips-linux-arm64"),
    "linux-x64": ("@next/swc-linux-x64-gnu", "@img/sharp-libvips-linux-x64"),
}
FILTERS = {"attested": {"env", "swc", "vips"}, "revision": {"sx"}, "copy": {"client"}}
FILTERS["all"] = set.union(*FILTERS.values())
WIDTHS = [1366, 768, 375, 320]
MAC_RELEASES = {"R10.35", "R10.38", "R10.39", "R10.40", "R10.41"}


def _state(page, value):
    expect(page.locator("#state")).to_have_attribute("data-state", value, timeout=30_000)
    button = expect(page.locator("#save"))
    if value == "matched":
        button.to_be_enabled()
    else:
        button.to_be_disabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _cards(page, root, platform, links):
    expect(page.locator("#platform")).to_have_value(platform)
    cards = page.locator("details[data-key]:visible")
    for name, keys in FILTERS.items():
        page.locator("#filter").select_option(name)
        expect(cards).to_have_count(len(keys))
        assert set(cards.evaluate_all("list => list.map(el => el.dataset.key)")) == keys
    for key, package in zip(("swc", "vips"), NATIVE[platform]):
        expect(page.locator(f'details[data-key="{key}"]:visible')).to_contain_text(package)
    for card in cards.all():
        if not card.evaluate("el => el.open"):
            card.locator("summary").first.click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    hrefs = page.locator("a[href]").evaluate_all("list => list.map(a => a.href)")
    assert hrefs
    for href in hrefs:
        url = urlsplit(href)
        assert url.scheme == "file" and not url.netloc and not url.query, "Non-local evidence link"
        path = Path(unquote(url.path)).resolve(strict=True)
        assert path.is_relative_to(root) and path.is_file()
        if url.fragment and path == root / "START.html":
            assert page.evaluate("id => !!document.getElementById(id)", unquote(url.fragment))
        links.add(href)


def _receipt(page, platform, source, selection="automatic"):
    with page.expect_download() as event:
        page.locator("#save").click()
    raw = event.value.path().read_bytes()
    report = json.loads(raw)
    release = source.name.split("-")[2]
    assert release in MAC_RELEASES and report["release"] == release
    assert report["expected_filename"] == source.name
    assert event.value.suggested_filename == f"Autograde-{release}-{platform}-match.json"
    assert report["schema"] == "autograde.portal-match.v1" and report["platform"] == platform
    assert report["matched"] is True and report["zip_sha256"] == sha256(source.read_bytes()).hexdigest()
    assert report["platform_selection"] == selection and report["host_checked"] is False
    assert all(report[key] is False for key in ("production_approved", "license_review_complete", "publisher_signed"))
    assert str(source.parent).encode() not in raw


def _stale_digest(page, source, wrong_size):
    # Hold a genuine result until the reviewer has selected a different file.
    # The delayed check must never re-enable export for the rejected selection.
    page.evaluate("""() => {
      const digest = crypto.subtle.digest.bind(crypto.subtle);
      crypto.subtle.digest = async (...args) => {
        crypto.subtle.digest = digest;
        const result = await digest(...args);
        await new Promise(resolve => {
          window.releaseCheck = resolve;
          document.documentElement.dataset.waitingDigest = '1';
        });
        return result;
      };
    }""")
    page.locator("#file").set_input_files(source)
    # A DOM assertion also works when the offline page disallows JS string evaluation.
    expect(page.locator("html")).to_have_attribute("data-waiting-digest", "1", timeout=30_000)
    expect(page.locator("#save")).to_be_disabled()
    page.locator("#file").set_input_files(wrong_size)
    _state(page, "mismatch")
    page.evaluate("""async () => {
      window.releaseCheck();
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }""")
    _state(page, "mismatch")


def run(root: Path, mac: Path, arm64: Path, amd64: Path, pictures: Path, other_mac: Path | None = None):
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    if pictures.is_relative_to(root):
        raise ValueError("Use a separate screenshot folder")
    pictures.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(pictures.iterdir()):
        raise ValueError("Use an empty screenshot folder")
    files = {"mac": mac, "linux-arm64": arm64, "linux-x64": amd64}
    releases = {key: source.name.split("-")[2] for key, source in files.items()}
    assert releases["mac"] in MAC_RELEASES
    mixed = releases["mac"] != "R10.35"
    assert releases["linux-arm64"] == releases["linux-x64"] == "R10.35"
    if other_mac:
        assert other_mac.name in {f"Autograde-Portal-{release}-macos-arm64.zip"
                                  for release in MAC_RELEASES - {releases["mac"]}}
    start = root / "START.html"
    assert start.resolve(strict=True).parent == root
    blocked, links = [], set()
    with TemporaryDirectory(prefix="ag-review-") as tmp, sync_playwright() as playwright:
        target = mac if mixed else amd64
        changed = Path(tmp) / target.name
        shutil.copyfile(target, changed)
        with changed.open("r+b") as stream:
            stream.seek(-1, 2)
            value = stream.read(1)[0]
            stream.seek(-1, 2)
            stream.write(bytes([value ^ 1]))
        assert changed.stat().st_size == target.stat().st_size
        short = Path(tmp) / "short" / amd64.name
        short.parent.mkdir()
        short.write_bytes(b"PK")

        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(offline=True, locale="ko-KR", accept_downloads=True, service_workers="block")
        page.set_default_timeout(5_000)
        page.on("pageerror", lambda error: blocked.append(str(error)))
        page.on("console", lambda msg: blocked.append(msg.text) if msg.type == "error" else None)
        page.on("request", lambda req: blocked.append("unexpected request") if req.url != start.as_uri() else None)
        page.on("websocket", lambda _: blocked.append("unexpected socket"))
        page.on("popup", lambda _: blocked.append("unexpected popup"))
        choose = page.locator("#file").set_input_files
        for width in WIDTHS:
            page.set_viewport_size(dict(width=width, height=900 if width > 500 else 820))
            page.emulate_media(color_scheme="dark" if width in (768, 375) else "light")
            page.goto(start.as_uri())
            assert not page.evaluate("navigator.onLine")
            expect(page.locator("script[src]")).to_have_count(0)
            expect(page.locator("#platform")).to_have_value("linux-x64")
            if mixed:
                expect(page.locator(".identity")).to_contain_text(f"Mac {releases['mac']} · Ubuntu R10.35")
            _state(page, "idle")
            for platform, source in (files.items() if width == 1366 else [("mac", mac), ("linux-x64", amd64)]):
                choose(source)
                _state(page, "matched")
                expect(page.locator("#platform")).to_have_value(platform)
                expect(page.locator("#filename")).to_have_text(source.name)
                if mixed:
                    expect(page.locator("#state")).to_contain_text(releases[platform])
                if width in (320, 1366) and platform in {"mac", "linux-x64"}:
                    page.evaluate("scrollTo(0, 0)")
                    kind = "mac-" if platform == "mac" else ""
                    page.screenshot(path=pictures / f"review-{kind}{width}.png")
                if width == 1366:
                    _receipt(page, platform, source)
                _cards(page, root, platform, links)
            if width == 1366:
                choose(changed)
                _state(page, "mismatch")
                choose(amd64)
                _state(page, "matched")
                choose(short)
                _state(page, "mismatch")
                _stale_digest(page, amd64, short)
                if other_mac:
                    choose(other_mac)
                    _state(page, "mismatch")
                    if mixed:
                        expect(page.locator("#state")).to_contain_text("Mac " + releases["mac"])
            page.locator("#platform").select_option("mac")
            _state(page, "idle")
            _cards(page, root, "mac", links)
            expect(page.locator("#auto")).not_to_be_checked()
            choose(arm64)
            _state(page, "mismatch")
            expect(page.locator("#platform")).to_have_value("mac")
            expect(page.locator("#state")).to_contain_text("다른 서버용")
            if width == 1366:
                choose(mac)
                _state(page, "matched")
                _receipt(page, "mac", mac, "manual")
            page.locator("#auto").check()
            _state(page, "idle")
            choose(arm64)
            _state(page, "matched")
            expect(page.locator("#platform")).to_have_value("linux-arm64")
            page.locator("#auto").uncheck()
            _state(page, "idle")
        assert not blocked, blocked
        browser.close()
        return dict(passed=True, offline=True, chrome=browser.version, widths=WIDTHS,
                    page_sha256=sha256(start.read_bytes()).hexdigest(), local_links=len(links),
                    platforms=list(files), releases=releases, downloads=4, filters={k: len(v) for k, v in FILTERS.items()},
                    rejected=["same_size_change", "wrong_size", "stale_match", "wrong_platform"]
                    + (["wrong_mac_release"] if other_mac else []), production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for item in ("review", "mac", "arm64", "amd64", "screenshots"):
        parser.add_argument(item, type=Path)
    parser.add_argument("--other-mac", type=Path, help="An incompatible Mac release to reject")
    args = parser.parse_args()
    inputs = [path.resolve(strict=True) for path in (args.review, args.mac, args.arm64, args.amd64)]
    print(json.dumps(run(*inputs, args.screenshots.resolve(),
                         args.other_mac.resolve(strict=True) if args.other_mac else None)))
