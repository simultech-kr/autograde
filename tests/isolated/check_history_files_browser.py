"""Exercise the operations-history supplier pages and six file sets in offline Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
import os
from pathlib import Path
import signal
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from scripts import history_supplier as supplier
from scripts.history_components import base, notices
from scripts.history_match import match
from scripts.qa_files import _cli_path, _read


def _browser(name, pin):
    """Keep the original harnesses and their release-specific globals untouched."""
    path = HERE / ("check_" + name + ".py")
    assert sha256(_read(path, 64 << 10)).hexdigest() == pin, name
    spec = spec_from_file_location("_history_" + name, path)
    module = module_from_spec(spec)
    # Two standalone harnesses prepend the repository to their import path.
    saved = sys.path[:]
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved
    return module


def _index(media):
    url = (media / supplier.INDEX).as_uri()
    tools = {base.FOLDER + "/index.html": "header code", notices.NAME: "#release", match.NAME: "#release"}
    archive = supplier.desk.FOLDER + ".zip"
    links = {*tools, *supplier.seats(media), archive, supplier.desk.FOLDER + "/START.html"}
    assert len(links) == 9 and all((media / link).is_file() for link in links)
    allowed = {url, *((media / link).as_uri() for link in (*tools, archive))}
    issues = []
    layouts = 0
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        page = browser.new_page(offline=True, service_workers="block", locale="ko-KR", accept_downloads=True)
        page.set_default_timeout(5000)
        page.on("request", lambda r: issues.append("unexpected resource") if r.url not in allowed else None)
        page.on("pageerror", lambda e: issues.append("page error"))
        page.on("console", lambda m: issues.append(m.type) if m.type == "error" else None)
        page.goto(url)
        expect(page.locator("header code")).to_have_text(supplier.VERSION)
        expect(page.locator("aside")).to_contain_text("출하 보류")
        expect(page.locator("main p code")).to_have_text(supplier.PREVIOUS)
        expect(page.locator("footer code")).to_contain_text("scripts/history_supplier.py --media ../output --check")
        assert sorted(page.locator("a").evaluate_all("els => els.map(e => e.getAttribute('href'))")) == sorted(links)
        for summary in page.locator("summary").all():
            summary.press("Enter")
        expect(page.locator("details:not([open])")).to_have_count(0)
        for width, theme in product((320, 375, 560, 920, 921, 1366), ("light", "dark")):
            page.set_viewport_size(dict(width=width, height=880))
            page.emulate_media(color_scheme=theme)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, theme)
            assert page.locator("a,summary").evaluate_all("els => els.every(e => e.getBoundingClientRect().height >= 44)")
            layouts += 1
        with page.expect_download() as saved:
            page.locator("a[download]").press("Enter")
        item = saved.value
        assert item.suggested_filename == archive
        assert sha256(item.path().read_bytes()).hexdigest() == supplier.DESK_ZIP
        item.delete()
        for link, selector in tools.items():
            page.locator(f'a[href="{link}"]').press("Enter")
            page.wait_for_url((media / link).as_uri())
            expect(page.locator(selector)).to_have_text(supplier.VERSION)
            page.go_back()
            page.wait_for_url(url)
        assert page.evaluate("!localStorage.length && !sessionStorage.length") and not issues, issues
    return dict(layouts=layouts, links=len(links), review_pages_opened=len(tools), desk_zip_sha256=supplier.DESK_ZIP)


def check(media):
    if not __debug__:
        raise RuntimeError("Run the browser checks with assertions enabled.")
    assert match.VERSION == base.VERSION == supplier.VERSION == "3405e7cc80d5"
    components = _browser("component_view", "206f7120e8b014260dafe1afd5506eb43d9016ee43ddfe696c2210c629a3ec65")
    handout = _browser("portal_notices", "b6674a5914d4dc97d29596855ed548da509ac81fc7dbb748d04469591af27f87")
    files = _browser("portal_file_match", "00957d278c4e613ca61a88312cffdb57c657e60c43434083ed3ac917518872a2")
    handout.supplier = notices
    files.app = match
    # prepare() in the file check verifies the index, components and notice receipt
    # against the six original bundles before any of these pages is opened.
    with TemporaryDirectory(prefix="autograde-history-files-") as folder:
        matched = files.check(media, Path(folder).resolve())
    assert not Path(folder).exists()
    receipt = match._reference(match.RECEIPT, match.REVIEW)
    assert receipt["release"] == supplier.VERSION and receipt["profiles"].keys() == matched["profiles"].keys()
    inventory = components.check(media / base.FOLDER)
    reports = handout.check(media / notices.NAME, media, receipt)
    index = _index(media)
    results = (matched, inventory, reports)
    assert all(row["passed"] and row["offline"] and row["production_approved"] is False for row in results)
    assert len(matched["profiles"]) == inventory["downloads"] == reports["profiles"] == 6
    return dict(release=supplier.VERSION, chrome=matched["chrome"], passed=True, offline=True, profiles=6,
                layouts=index["layouts"] + sum(row["layouts"] for row in results), supplier=index,
                components=inventory, notices=reports, match=matched, temporary_removed=True,
                external_requests=0, request_sent=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    sys.stdout.buffer.write(base.encode(check(args.media)))
