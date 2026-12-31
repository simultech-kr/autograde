"""Exercise the six institution-facing disclosure pages in offline Chrome."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
TARGETS = {
    "macos-arm64": ("Mac · Apple Silicon", "darwin-arm64"),
    "ubuntu-arm64": ("Ubuntu 24.04 · ARM64", "linux-arm64"),
    "ubuntu-amd64": ("Ubuntu 24.04 · AMD64", "linux-x64"),
}
WIDTHS = (320, 390, 768, 1280)
THEMES = ("light", "dark")
CAPTURE = "google-ubuntu-arm64"


def _layouts(page, key, state):
    colors = set()
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size(dict(width=width, height=910))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("""() => {
            if (document.documentElement.scrollWidth > innerWidth) return false;
            for (const el of document.querySelectorAll('main,button,#profile,#result,#notices,#bom,#details')) {
                const r = el.getBoundingClientRect();
                if (!r.width) continue;
                if (r.left < -1 || r.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1) return false;
            }
            return true;
        }"""), (key, state, width, theme)
        colors.add(page.evaluate("getComputedStyle(document.body).color"))
    assert len(colors) == len(THEMES), (key, state, colors)
    return len(WIDTHS) * len(THEMES)


def _details(raw, target):
    data = json.loads(raw)
    for flag in ("production_approved", "redistribution_approved", "license_review_complete"):
        assert data[flag] is False
    vips = data["vips"]
    assert vips["package"] == "@img/sharp-libvips-" + TARGETS[target][1] and vips["version"] == "1.3.4"
    names = {item["name"]: item for item in vips["components"]}
    assert len(names) == len(vips["components"]) == 29 and "libnsgif" in names
    assert all(name and row["declaration"] for name, row in names.items())
    assert [name for name, row in names.items() if not row["version"]] == ["libnsgif"]


def _downloads(page, expected, target):
    names, pins = set(), {}
    assert set(expected) == {"notices", "bom", "details"}
    for kind, payload in expected.items():
        button = page.locator("#" + kind)
        expect(button).to_be_visible()
        expect(button).to_be_enabled()
        with page.expect_download() as saved:
            button.press("Enter")
        item = saved.value
        name = item.suggested_filename
        assert name == Path(name).name and name.endswith(".txt" if kind == "notices" else ".json")
        assert name not in names and item.failure() is None
        names.add(name)
        raw = item.path().read_bytes()
        assert raw and raw == payload, (kind, name)
        item.delete()
        pins[kind] = sha256(raw).hexdigest()
        if kind == "details":
            _details(raw, target)
        elif kind == "bom":
            data = json.loads(raw)
            assert data["bomFormat"] == "CycloneDX" and data["specVersion"] == "1.6"
        else:
            assert all(name in raw for name in (b"client-only", b"@next/env", b"saxes"))
    return pins


def _load(page, data, state):
    # Always use the same filename so a previous success cannot mask a changed profile.
    page.locator("#installed").set_input_files(dict(name="installed.cdx.json", mimeType="application/json",
                                                   buffer=data))
    result = page.locator("#result")
    expect(result).to_have_attribute("data-state", state)
    expect(result).to_be_visible()
    expect(result).not_to_be_empty()
    return result.inner_text()


def _edited_reports(valid):
    def encode(data):
        return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2)+"\n").encode()

    def flip(value):
        return ("0" if value[0] != "0" else "1") + value[1:]

    for attr in ("manifest", "duplicate", "missing", "version", "integrity", "input-bom-sha256",
                 "kit-sha256", "release", "installed-next-vendor"):
        doc = json.loads(valid)
        components = doc["components"]
        nextjs, = [c for c in components if c["purl"].startswith("pkg:npm/next@")]
        if attr in ("manifest", "integrity"):
            field = "manifest-sha256" if attr == "manifest" else "registry-integrity"
            prop, = (p for p in nextjs["properties"] if p["name"] == "autograde:" + field)
            prop["value"] = flip(prop["value"])
        elif attr == "version":
            nextjs["version"] = "0.0.0"
        elif attr == "duplicate":
            components.append(dict(nextjs, **{"bom-ref": "component-999"}))
        elif attr == "missing":
            components.remove(nextjs)
        else:
            prop, = (p for p in doc["metadata"]["properties"] if p["name"] == "autograde:" + attr)
            prop["value"] = flip(prop["value"])
        yield encode(doc), "different"
    yield valid.replace(b'"version": 1\n}', b'"version": 1,\n  "version": 1\n}'), "invalid"
    yield b" " * (512 * 1024 + 1), "invalid"


def _race(page, valid, other):
    # Complete the earlier read only after a new selection has already been compared.
    for first, last, outcome in ((valid, other, "different"), (other, valid, "matched")):
        page.evaluate("""() => {
          const read = File.prototype.arrayBuffer;
          File.prototype.arrayBuffer = function() {
            File.prototype.arrayBuffer = read;
            return new Promise(resolve => {
              window.completeRead = async () => {
                resolve(await read.call(this));
                await new Promise(done => requestAnimationFrame(done));
              };
            });
          };
        }""")
        _load(page, first, "working")
        result = _load(page, last, outcome)
        page.evaluate("() => window.completeRead()")
        assert page.locator("#result").get_attribute("data-state") == outcome
        assert page.locator("#result").inner_text() == result


def _expand(page, key):
    page.locator("#help summary").click()
    page.locator("#proof summary").click()
    page.locator("#libs summary").click()
    page.locator("#gaps summary").first.click()
    expect(page.locator("#gaps details")).to_have_count(5)
    expect(page.locator("#libraries tr")).to_have_count(29)
    field = page.locator("#filter")
    field.fill("LiBnSgiF")
    expect(page.locator("#libraries tr")).to_have_count(1)
    expect(page.locator("#libraries")).to_contain_text("미확인")
    field.fill("nothing matches")
    expect(page.locator("#libraries tr")).to_have_count(0)
    field.fill("")
    expect(page.locator("#libraries tr")).to_have_count(29)
    return _layouts(page, key, "expanded")


def check(pages, cases, screenshot=None):
    keys = {f"{e}-{t}" for e, t in product(EDITIONS, TARGETS)}
    assert pages.keys() == cases.keys() == keys
    events, pins, downloads = [], {}, []
    image = None
    layouts = rejections = recoveries = 0
    with TemporaryDirectory(prefix="institution disclosure ") as tmp:
        folder = Path(tmp).resolve(strict=True)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            for key in sorted(keys):
                edition, target = key.split("-", 1)
                path = folder / (key + ".html")
                path.write_bytes(pages[key])
                url = path.as_uri()
                context = browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                              reduced_motion="reduce", locale="ko-KR", color_scheme="light",
                                              viewport={"width": 1280, "height": 910})
                context.set_default_timeout(4000)
                context.on("request", lambda r: events.append("resource") if r.url != url else None)
                context.on("weberror", lambda _: events.append("error"))
                context.on("console", lambda m: events.append("console") if m.type == "error" else None)
                page = context.new_page()
                page.on("websocket", lambda _: events.append("socket"))
                page.on("download", lambda d: downloads.append(d.suggested_filename))
                page.goto(url)
                label = f"{EDITIONS[edition]} · {TARGETS[target][0]}"
                expect(page.locator("#profile")).to_have_text(label)
                layouts += _layouts(page, key, "initial")
                pins[key] = _downloads(page, cases[key]["downloads"], target)
                valid = cases[key]["installed"]
                matched = _load(page, valid, "matched")
                layouts += _layouts(page, key, "matched")
                if screenshot and key == CAPTURE:
                    page.emulate_media(color_scheme="light")
                    # Use one viewport to avoid compositor tiles from the previous theme/size.
                    page.evaluate("() => {document.activeElement.blur(); window.scrollTo(0,0)}")
                    height = page.evaluate("document.documentElement.scrollHeight")
                    assert 910 <= height < 2600
                    page.set_viewport_size(dict(width=1280, height=height))
                    page.evaluate("() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))")
                    assert page.evaluate("window.scrollY === 0 && document.documentElement.scrollHeight <= innerHeight")
                    image = page.screenshot(animations="disabled")

                other = "google" if edition == "standard" else "standard"
                cpu = "ubuntu-arm64" if target != "ubuntu-arm64" else "ubuntu-amd64"
                failures = [(cases[edition + "-" + cpu]["installed"], "different"),
                            (cases[other + "-" + target]["installed"], "different"),
                            (b"", "invalid"), (b'{"broken":', "invalid")]
                failures.extend(_edited_reports(valid))
                failures.append((cases[key]["downloads"]["bom"], "different"))
                for raw, state in failures:
                    after = _load(page, raw, state)
                    assert after != matched, (key, state)
                    if raw == cases[key]["downloads"]["bom"]:
                        assert "설치 전 구성 명세" in after and "installed.cdx.json" in after
                    rejections += 1
                    layouts += _layouts(page, key, state)
                    assert _load(page, valid, "matched") == matched
                    recoveries += 1
                _race(page, valid, failures[0][0])
                layouts += _expand(page, key)
                expect(page.locator("#profile")).to_have_text(label)
                assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                    !(await indexedDB.databases()).length && !(await caches.keys()).length""")
                assert page.url == url and len(context.pages) == 1 and not context.cookies()
                assert path.read_bytes() == pages[key]
                context.close()
    assert not events and len(downloads) == 3 * len(keys) and not folder.exists(), events
    if screenshot:
        assert image
        with screenshot.open("xb") as stream:
            stream.write(image)
    return dict(passed=True, chrome=version, profiles=len(keys), layouts=layouts, widths=WIDTHS, themes=THEMES,
                downloads=len(downloads), download_sha256=pins, rejections=rejections, recoveries=recoveries, stale_reads=len(keys)*2,
                page_sha256={key: sha256(body).hexdigest() for key, body in pages.items()},
                screenshot_sha256=sha256(image).hexdigest() if image else None, temporary_removed=True,
                client_storage_empty=True, offline=True, external_requests=0, production_approved=False)
