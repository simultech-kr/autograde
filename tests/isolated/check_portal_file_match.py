"""Match the six original handout pairs with the retained installers in offline Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import match_portal_files as app
from scripts.qa_files import _cli_path


def download(page, selector, path):
    page.wait_for_timeout(190)
    with page.expect_download() as saved:
        page.locator(selector).press("Enter")
    item = saved.value
    assert item.suggested_filename == path.name
    item.save_as(path)
    item.delete()


def invalid(page, kind, path, message):
    page.set_input_files("#" + kind, path)
    expect(page.locator("#" + kind + "-state")).to_contain_text(message)
    expect(page.locator("#save")).to_be_disabled()
    expect(page.locator("#saved")).to_be_empty()


def inspect_layout(page):
    page.locator("#more summary").press("Enter")
    for width, theme in product((320, 375, 640, 768, 1024, 1366), ("light", "dark")):
        page.set_viewport_size(dict(width=width, height=880))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, theme)
        assert page.locator("a,summary,select,button,.pick").evaluate_all(
            "els => els.every(el => el.getBoundingClientRect().height >= 44)")
    page.locator("#more summary").press("Enter")
    page.emulate_media(color_scheme="light")


def check_profile(page, data, media, folder, edition, target):
    key = edition + "-" + target
    spec = data["profiles"][key]
    paths = {k: folder / v["name"] for k, v in spec["files"].items()}
    paths["installer"] = media / app.intake.PORTAL / paths["installer"].name
    page.select_option("#target", "")
    page.select_option("#edition", edition)
    expect(page.locator("#installer")).to_be_disabled()
    expect(page.locator("#save")).to_be_disabled()
    page.select_option("#target", target)
    expect(page.locator("#count")).to_have_text("0")
    assert page.locator("input").evaluate_all("els => els.every(e => !e.files.length)")
    for role, path in paths.items():
        page.set_input_files("#" + role, path)
    expect(page.locator("#status")).to_have_text("파일 3개 일치 · 출하 보류")
    expect(page.locator("#save")).to_be_enabled()
    inspect_layout(page)
    receipt = folder / ("Autograde-match-" + app.VERSION + "-" + key + ".json")
    download(page, "#save", receipt)
    record = app.compare(data, edition, target, paths, receipt)
    assert record["target"] == target and record["edition"] == edition
    assert record["delivery_signature_checked"] is False and record["production_approved"] is False
    other = next(t for t in data["targets"] if t != target)
    wrong = edition + "-" + other
    for role in ("report", "bom"):
        path = folder / data["profiles"][wrong]["files"][role]["name"]
        invalid(page, role, path, data["targets"][other])
        try:
            app.compare(data, edition, target, {**paths, role: path}, receipt)
        except ValueError:
            pass
        else:
            raise AssertionError("Accepted documents for a different machine")
        page.set_input_files("#" + role, paths[role])
        expect(page.locator("#save")).to_be_enabled()
    opposite = next(e for e in data["editions"] if e != edition)
    invalid(page, "installer", paths["installer"].with_name(app.intake.server(opposite)), data["editions"][opposite])
    page.set_input_files("#installer", paths["installer"])
    expect(page.locator("#save")).to_be_enabled()
    return sha256(receipt.read_bytes()).hexdigest()


def errors(page, folder, key):
    path = folder / (key + ".txt")
    body = path.read_bytes()
    invalid(page, "report", dict(name=path.name, mimeType="text/plain", buffer=b"x" + body[1:]), "내용 불일치")
    invalid(page, "report", dict(name=path.name, mimeType="text/plain", buffer=b""), "크기 불일치")
    invalid(page, "report", folder / (key + ".cdx.json"), "구성 명세")
    page.set_input_files("#report", dict(name="renamed.txt", mimeType="text/plain", buffer=body))
    expect(page.locator("#save")).to_be_enabled()
    page.set_input_files("#report", [])
    expect(page.locator("#save")).to_be_disabled()
    expect(page.locator("#count")).to_have_text("2")
    # Delay exactly one local read. An earlier selection may finish after its replacement.
    for replace_profile in (False, True):
        page.evaluate("""() => {
          const original = File.prototype.arrayBuffer;
          File.prototype.arrayBuffer = function() {
            File.prototype.arrayBuffer = original;
            return new Promise(resolve => {window.resumeRead = () => resolve(original.call(this))});
          }
        }""")
        page.set_input_files("#report", path)
        expect(page.locator("#report-state")).to_have_text("대조 중…")
        if replace_profile:
            page.select_option("#target", "macos-arm64" if "macos" not in key else "ubuntu-arm64")
        else:
            invalid(page, "report", dict(name=path.name, mimeType="text/plain", buffer=b"old"), "크기 불일치")
        page.evaluate("() => window.resumeRead()")
        page.wait_for_timeout(100)
        expect(page.locator("#save")).to_be_disabled()
        expect(page.locator("#count")).to_have_text("0" if replace_profile else "2")
    page.evaluate("() => {File.prototype.arrayBuffer = () => Promise.reject(new Error('unreadable'))}")
    invalid(page, "report", path, "읽을 수 있는지")
    page.reload()
    expect(page.locator("#installer")).to_be_disabled()
    expect(page.locator("#save")).to_be_disabled()


def check(media, folder):
    assert __debug__
    data = app.prepare(media)
    summary = app.verify_page(media, data)
    issues, checked = [], {}
    allowed = {(media / f).as_uri() for f in (app.NAME, app.notices.NAME, app.supplier.INDEX)}
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as br:
        context = br.new_context(accept_downloads=True, offline=True, service_workers="block", locale="ko-KR")
        context.set_default_timeout(5000)
        context.on("request", lambda r: issues.append("unexpected resource") if r.url not in allowed else None)
        context.on("weberror", lambda e: issues.append(str(e.error)[:100]))
        context.on("console", lambda e: issues.append(e.text[:100]) if e.type == "error" else None)
        page = context.new_page()
        page.goto((media / app.NAME).as_uri())
        expect(page.locator("#save")).to_be_disabled()
        with context.expect_page() as tab:
            page.locator("#supplier").press("Enter")
        supplier = tab.value
        supplier.wait_for_load_state()
        assert supplier.url == (media / app.supplier.INDEX).as_uri()
        supplier.close()
        with context.expect_page() as tab:
            page.locator("#handout").press("Enter")
        source = tab.value
        source.wait_for_load_state()
        assert source.url == (media / app.notices.NAME).as_uri()
        for edition, target in product(data["editions"], data["targets"]):
            key = edition + "-" + target
            source.select_option("#edition", edition)
            source.select_option("#target", target)
            for button, suffix in [("#txt", ".txt"), ("#cdx", ".cdx.json")]:
                download(source, button, folder / (key + suffix))
        source.close()
        for edition, target in product(data["editions"], data["targets"]):
            key = edition + "-" + target
            checked[key] = check_profile(page, data, media, folder, edition, target)
        assert checked == summary["records"]
        ask = folder / ("request-markers-" + app.VERSION + ".txt")
        download(page, "#request", ask)
        assert ask.read_bytes() == data["request"].encode()
        errors(page, folder, key)
        assert page.evaluate("!localStorage.length && !sessionStorage.length") and not issues, issues
        return dict(chrome=br.version, offline=True, file_sha256=summary["sha256"], profiles=checked,
                    layouts=12 * len(checked), handout_files=len(checked) * 2, mismatches=3 * len(checked),
                    stale_read_discarded=True, request_sent=False, production_approved=False, passed=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--media", type=_cli_path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="autograde-match-") as tmp:
        result = check(args.media, Path(tmp).resolve())
    assert not Path(tmp).exists()
    sys.stdout.buffer.write(app.encode(dict(**result, temporary_removed=True)))
