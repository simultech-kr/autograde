"""Exercise real release files in offline Chrome. No signed order or school data is needed."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import school_grader
from scripts.qa_files import _cli_path, _read
from scripts.school_evidence import bundle


WIDTHS = (320, 390, 760, 761, 920, 1280)
THEMES = ("light", "dark")
VIEW = {"width": 1200, "height": 880}
SAMPLE = "standard-ubuntu-amd64"


def layouts(page):
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size(dict(VIEW, width=width))
        page.emulate_media(color_scheme=theme)
        clipped = page.evaluate("""() => [...document.querySelectorAll(
          'html,section,main,article,button,select,a,li,code,details,dd,summary')].filter(n => {
          const b = n.getBoundingClientRect();
          return b.width && (b.left < -1 || b.right > innerWidth+1 || n.scrollWidth > n.clientWidth+2 &&
             getComputedStyle(n).display !== 'inline')
        }).map(n => [n.tagName,n.className,n.id,n.scrollWidth,n.clientWidth]).slice(0,3)""")
        assert not clipped, (width, theme, clipped)
    page.set_viewport_size(VIEW)
    page.emulate_media(color_scheme="light")
    return len(WIDTHS)*len(THEMES)


def shot(page, folder, name):
    if folder:
        page.evaluate("window.scrollTo(0,0)")
        with (folder / name).open("xb") as dest:
            dest.write(page.screenshot())


def select(page, files, count, fail=None):
    with page.expect_file_chooser() as event:
        page.locator("#pick").click()
    event.value.set_files(files)
    expect(page.locator("#pick")).to_be_enabled()
    expect(page.locator("#count")).to_have_text(f"{count} / 3")
    if fail:
        expect(page.locator('#panel[data-state="error"]')).to_be_visible()
        expect(page.locator("#status")).to_contain_text(fail)
    if fail or count < 3:
        expect(page.locator("#save")).to_be_disabled()
        expect(page.locator("#zipHash")).to_have_text("")
        expect(page.locator("#summary")).to_be_hidden()


def interrupt(page, file):
    """Delay a selected File read, reset, then finish the stale read and a fresh turn."""
    page.evaluate("""() => {
      delete window.completeRead;
      const digest = crypto.subtle.digest.bind(crypto.subtle);
      crypto.subtle.digest = async function(...args) {
        delete crypto.subtle.digest;
        const result = await digest(...args);
        return new Promise(resolve => { window.completeRead = () => resolve(result); });
      };
    }""")
    page.locator("#files").set_input_files([file])
    page.wait_for_function("() => !!window.completeRead")
    page.locator("#reset").click()
    page.evaluate("() => new Promise(done => { window.completeRead(); requestAnimationFrame(() => done()); })")
    expect(page.locator("#pick")).to_be_enabled()
    expect(page.locator("#save")).to_be_disabled()
    expect(page.locator("#count")).to_have_text("0 / 3")
    expect(page.locator("#zipHash")).to_have_text("")


def reader(context, folder, raw, key, shots):
    with ZipFile(BytesIO(raw)) as source:
        allowed = {"START.html", "portal-notices.txt", "portal.cdx.json", "index.json", "SHA256SUMS"}
        allowed.update("grader-linux-" + key.split("-")[-1] + suffix for suffix in (".cdx.json", ".txt"))
        data = json.loads(source.read("index.json"))
        assert data["profile"] == key and data["release"] == bundle.VERSION
        assert data["totals"] == {"sources":31,"texts":86,"references":96}
        for lib in data["env"]["libraries"] + data["vips"]["libraries"]:
            for record in lib["sources"]:
                for ref in record["notices"]:
                    path = "sources/" + ref["sha256"] + ".txt"
                    assert sha256(source.read(path)).hexdigest() == ref["sha256"]
                    allowed.add(path)
        refs = [r for gap in data["portal"]["missing_direct_notice"] for r in gap["sources"]]
        for ref in refs:
            path = "sources/" + ref["sha256"] + ".txt"
            assert sha256(source.read(path)).hexdigest() == ref["sha256"]
            allowed.add(path)
        assert len(allowed) == len(source.namelist()) and set(source.namelist()) == allowed
        for name in allowed:
            dst = folder / name
            dst.parent.mkdir(exist_ok=True)
            with dst.open("xb") as out:
                out.write(source.read(name))
    page = context.new_page()
    page.goto((folder/"START.html").as_uri())
    expect(page.locator("#ready")).to_be_visible()
    expect(page.locator("#profile")).to_have_text(data["title"])
    expect(page.locator(".gap")).to_have_count(5)
    expect(page.locator(".library")).to_have_count(31)
    expect(page.locator("a.notice")).to_have_count(96)
    expect(page.locator("a.reference")).to_have_count(len(refs))
    hrefs = page.locator("a").evaluate_all("links => links.map(link => link.getAttribute('href'))")
    assert set(hrefs) == allowed - {"SHA256SUMS","START.html"}
    total = layouts(page)
    page.locator("#group").select_option("env")
    expect(page.locator(".library:visible")).to_have_count(2)
    page.locator("#query").fill("dotenv-expand")
    expect(page.locator(".library:visible")).to_have_count(1)
    page.locator(".library:visible summary").first.click()
    with context.expect_page() as popup:
        page.locator("a.notice:visible").first.click()
    source = popup.value
    source.wait_for_load_state()
    assert source.url.endswith(data["env"]["libraries"][1]["sources"][0]["notices"][0]["sha256"] + ".txt")
    assert source.locator("body").inner_text().strip()
    source.close()
    if key == SAMPLE:
        shot(page,shots,"reader.png")
    page.locator("#group").select_option("vips")
    expect(page.locator("#empty")).to_be_visible()
    page.locator("#reset").click()
    expect(page.locator("#query")).to_be_focused()
    expect(page.locator(".library:visible")).to_have_count(31)
    page.locator("#pendingGo").click()
    expect(page.locator("#pendingTitle")).to_be_focused()
    for group, count in (("vips",29), ("env",2)):
        button = page.locator(f'button[data-filter="{group}"]')
        button.locator("..").locator("summary").click()
        button.click()
        expect(page.locator("#query")).to_be_focused()
        expect(page.locator(".library:visible")).to_have_count(count)
    page.locator("#reset").click()
    page.locator("#toSearch").click()
    expect(page.locator("#query")).to_be_focused()
    page.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true })")
    total += layouts(page)
    page.close()
    return total


def materials(media, work):
    base = {}
    for arch in ("amd64","arm64"):
        target = "ubuntu-" + arch
        name = bundle.school.receipt.grader(target)
        folder = work / arch
        folder.mkdir()
        notice = folder / "grader-notices.txt"
        notice.write_bytes(school_grader.files(media, target)[notice.name])
        base[arch] = [media / school_grader.GRADERS / arch / name, notice]
    for key, inputs, _, html in bundle.portals(media):
        folder = work / key
        folder.mkdir()
        page = folder / "components.html"
        page.write_bytes(html)
        files = [page, *base[key.split("-")[-1]]]
        assert all(bundle.school.receipt.item(_read(p, 50<<20)) == inputs[p.name] for p in files)
        yield key, files


def run(media, document, shots):
    if shots:
        assert shots.is_absolute() and shots.resolve() == shots
        shots.mkdir(mode=0o700)
    checked = _read(document, bundle.LIMIT)
    errors, external, profiles = [], [], {}
    with TemporaryDirectory(prefix="autograde-evidence-") as scratch, sync_playwright() as client:
        work = Path(scratch).resolve()
        browser = client.chromium.launch(channel="chrome")
        ctx = browser.new_context(offline=True,viewport=VIEW,accept_downloads=True)
        ctx.on("request", lambda r: external.append(r.url.split(":")[0]) if not r.url.startswith(("file:","blob:")) else None)
        ctx.on("page",lambda p: p.on("pageerror", lambda exc: errors.append(str(exc)[:100])))
        ctx.on("console",lambda m: errors.append(m.text[:100]) if m.type == "error" else None)
        p = ctx.new_page()
        p.goto(document.as_uri())
        expect(p.locator("#pick")).to_be_enabled()
        expect(p.locator("#save")).to_be_disabled()
        total = layouts(p)
        shot(p,shots,"select.png")
        bad = work / "changed"
        bad.mkdir()
        bad_page = bad / "components.html"
        wrong = work / "other.txt"
        wrong.write_text("test")
        failures = 0
        for key, files in materials(media,work):
            if p.locator("#reset").is_enabled():
                p.locator("#reset").click()
            select(p,[files[0]],1)
            select(p,files[1:],3)
            expect(p.locator("#save")).to_be_enabled()
            total += layouts(p)
            if key == SAMPLE:
                shot(p,shots,"matched.png")
            with p.expect_download() as dl:
                p.locator("#save").click()
            download = dl.value
            assert download.suggested_filename == f"Autograde-Evidence-{bundle.VERSION}-{key}.zip"
            raw = download.path().read_bytes()
            pin = bundle.digest(raw)
            assert p.locator("#zipHash").text_content() == pin
            profiles[key] = pin
            download.delete()
            with TemporaryDirectory(dir=work) as folder:
                total += reader(ctx,Path(folder),raw,key,shots)
            interrupt(p, files[0])
            changed = bad / files[1].name
            with changed.open("wb") as dest:
                dest.truncate(files[1].stat().st_size)
            select(p, [files[0], changed, files[2]], 0, "지문")
            changed.unlink()
            select(p,[wrong],0,"세 종류")
            select(p,[files[0], files[0]],0,"세 종류")
            original = files[0].read_bytes()
            bad_page.write_bytes(original[:-1])
            select(p,[bad_page],0,"크기")
            bad_page.write_bytes(original[:-1] + bytes([original[-1]^1]))
            select(p,[bad_page,*files[1:]],0,"지문")
            alternate = work / ("arm64" if key.endswith("amd64") else "amd64") / "grader-notices.txt"
            select(p,[*files[:2],alternate],0,"다른 기종")
            bad_notice = bad / "grader-notices.txt"
            body = files[2].read_bytes()
            bad_notice.write_bytes(bytes([body[0]^1]) + body[1:])
            select(p,[files[0]],1)
            select(p,[bad_notice],1,"지문")
            if key == SAMPLE:
                total += layouts(p)
            failures += 7
            select(p,files,3)
            expect(p.locator("#save")).to_be_enabled()
            p.locator("#reset").click()
            expect(p.locator("#save")).to_be_disabled()
            expect(p.locator("#count")).to_have_text("0 / 3")
        assert not errors and not external and len(profiles) == 6, (errors,external,len(profiles))
        ctx.close()
        browser.close()
    assert not work.exists() and _read(document,bundle.LIMIT) == checked
    return dict(profiles=profiles, downloads=len(profiles), layouts=total, rejected=failures, interrupted=len(profiles),
                sha256=bundle.digest(checked), release=bundle.VERSION, external_requests=len(external),
                errors=len(errors), scratch_removed=True, **bundle.FLAGS)


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--document", type=_cli_path)
    parser.add_argument("--screenshots", type=_cli_path)
    options = parser.parse_args()
    if not __debug__:
        parser.error("Python의 최적화 옵션을 해제하세요.")
    os.umask(0o077)
    print(json.dumps(run(options.media, options.document or options.media / bundle.NAME,
                         options.screenshots), sort_keys=True, indent=2))
