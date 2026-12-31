"""Exercise the built R10.49.28.2 or R10.49.29 review in offline Chrome, without supplying any files.

Run with --folder /absolute/path/to/review [--edition R10.49.29] [--screens /new/directory].
Only the fixed local template is executed. No grading image or server is started.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_distribution_review as build
    from scripts import build_portal_distribution as current, portal_review_reference as pins
finally:
    sys.path.pop(0)


EDITIONS = (build.RELEASE, pins.RELEASE)
WIDTHS = (1366, 768, 320)
CONFIGS = [("standard", "ubuntu-amd64"), ("standard", "macos-arm64"),
           ("google", "macos-arm64"), ("google", "ubuntu-amd64")]


def _local(folder, name):
    path = folder / name
    assert name and not Path(name).is_absolute() and path.resolve(strict=True) == path and path.is_file(), name
    return path


def _check_sums(folder):
    raw = _local(folder, "SHA256SUMS").read_bytes()
    names = set()
    for row in raw.decode().splitlines():
        digest, name = row.split("  ", 1)
        assert name not in names and name != "SHA256SUMS"
        assert sha256(_local(folder, name).read_bytes()).hexdigest() == digest, name
        names.add(name)
    assert names and names == {p.relative_to(folder).as_posix() for p in folder.rglob("*")
                               if p.is_file() and p != folder / "SHA256SUMS"}
    return sha256(raw).hexdigest()


def _load(folder, *, edition=EDITIONS[0]):
    """Only run the packaged UI if reconstructed from the expected trusted code."""
    config = json.loads(_local(folder, "distribution.json").read_bytes())
    report = json.loads(_local(folder, "grader/report.json").read_bytes())
    assert edition in EDITIONS and config["release"] == report["release"] == edition
    _check_sums(folder)
    catalog = build.intake.catalog(edition)
    assert config["packages"] == {
        role: dict(name=name, bytes=size, sha256=pin, release=catalog.versions[role])
        for name, (role, _, size, pin) in catalog.packages.items()
    }
    assert config["server"] == catalog.versions["institution"]
    proof = sha256(_local(folder, "browser-sources.json").read_bytes()).hexdigest()
    assert proof == config["browser_proof_sha256"]
    if edition == pins.RELEASE:
        assert proof == pins.BROWSER
        assert config["comparison_tool_sha256"] == pins.TOOL and config["index_sha256"] == pins.INDEX
        assert config["source_evidence"] == current.LIBNSGIF
        assert config["packages"] == json.loads(_local(folder, "browser-sources.json").read_bytes())["packages"]
        assert _check_sums(folder / "server") == config["server_review_sha256"]
        assert sha256(_local(folder, "server/report.json").read_bytes()).hexdigest() == pins.REPORT
        assert sha256(_local(folder, "server/review-targets.json").read_bytes()).hexdigest() == pins.INDEX
        assert sha256(_local(folder, "server/Autograde-Compare.pyz").read_bytes()).hexdigest() == pins.TOOL
        for key, pin in current.LIBNSGIF.items():
            assert sha256(_local(folder, "server/native/" + key).read_bytes()).hexdigest() == pin
        assert _local(folder, "web/libnsgif.json").read_bytes() == _local(folder, "server/native/libnsgif.json").read_bytes()
        comparison = json.loads(_local(folder, "server/comparison.json").read_bytes())
        assert comparison["release"] == edition and comparison["tool"] == pins.TOOL
        assert comparison["report_sha256"] == pins.INDEX
        assert _local(folder, "server/CHECK.html").read_bytes() == current.render_check(comparison)
    else:
        assert proof == build.BROWSER_PROOF and config["server_review_sha256"] == build.SERVER_REVIEW
    for item in (config, report):
        assert item["production_approved"] is item["license_review_complete"] is False
        assert item["live_host_inspected"] is False
    assert config["graders"] == report["images"]
    for arch, image in config["graders"].items():
        assert image["name"] == build.grader_name(arch)
        assert image["sha256"] == build.images.vendor.GRADERS[image["name"]]
    assert config["signed"] is False
    assert sha256(_local(folder, "dual-cpu.json").read_bytes()).hexdigest() == (
        config["example_results_sha256"]) == build.EXERCISE_PROOF
    keys = ("name", "version", "group", "targets", "notices")
    entries = [{key: row[key] for key in keys} for row in report["components"]]
    data = dict(config, entries=entries)
    if edition == pins.RELEASE:
        expected = current.render(config, report["components"])
    else:
        template = build.TEMPLATE.read_text().replace("@LOGIC@", build.TEMPLATE.with_suffix(".js").read_text())
        expected = build.opening.render(data, template=template)
    assert _local(folder, "START.html").read_bytes() == expected
    assert set(config["environments"]) == {f"{edition}/{platform}" for edition, platform in CONFIGS}
    for row in entries:
        assert row["notices"]
        for notice in row["notices"]:
            original = _local(folder, "grader/" + notice).read_bytes()
            assert notice == "notices/" + sha256(original).hexdigest() + ".txt", notice
    inventory, scopes, desk = (json.loads(_local(folder, "server/" + f + ".json").read_bytes())
                               for f in ("report", "scope", "rows"))
    servers = current.PORTAL if edition == pins.RELEASE else build.server.SERVERS
    assert config["environments"] == build.selected(scopes["environments"], config["graders"], servers=servers)
    assert _local(folder, "server/START.html").read_bytes() == build.server.render(inventory, scopes)
    assert _local(folder, "server/review.html").read_bytes() == build.server.desk._render(desk)
    return data


def _links(page, folder):
    for href in page.locator("a").evaluate_all("els=>els.map(el=>el.getAttribute('href'))"):
        assert href
        url = urlsplit(href)
        assert not (url.netloc or url.scheme or url.query), href
        if url.path:
            _local(folder, unquote(url.path))
        else:
            assert url.fragment and page.evaluate("id=>!!document.getElementById(id)", url.fragment), href


def _open_files(page, folder, allowed, edition):
    """In Chrome on file:// a JSON download attribute can navigate away and lose the review."""
    paths = ("dual-cpu.json", "grader/software.cdx.json", "browser-sources.json", "web/registry.json",
             "web/font.json", "web/unistore.json", "server/START.html", "server/review.html")
    if edition == pins.RELEASE:
        paths += ("web/libnsgif.json",)
    before = page.url
    assert not page.locator('a[download][href$=".json"]').count()
    notice = page.locator("#list li a").first.get_attribute("href")
    allowed.update(_local(folder, name).as_uri() for name in (*paths, notice))
    for href in (*paths, notice):
        link = page.locator(f'a[href="{href}"]').first
        assert link.get_attribute("target") == "_blank"
        assert {"noopener", "noreferrer"} <= set(link.get_attribute("rel").split())
        target = _local(folder, href)
        with page.expect_popup() as event:
            link.click()
        with event.value as viewer:
            viewer.wait_for_load_state("load")
            assert viewer.url == target.as_uri() and not viewer.evaluate("!!window.opener"), href
            if target.suffix == ".json":
                assert json.loads(viewer.locator("pre").first.text_content()) == json.loads(target.read_bytes())
            elif target.suffix == ".html":
                assert viewer.locator("h1").is_visible()
            else:
                assert viewer.locator("body").inner_text().strip()
        assert page.url == before and page.locator("#query").input_value() == "openssl"
    for href in ("server/issues.csv", "server/supplements/web-notices.zip"):
        target = _local(folder, href)
        allowed.add(target.as_uri())
        with page.expect_download() as event:
            page.locator(f'a[download][href="{href}"]').click()
        download = event.value
        assert download.suggested_filename == target.name
        assert download.path().read_bytes() == target.read_bytes()
        download.delete()
        assert page.url == before and page.locator("#query").input_value() == "openssl"


def _fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.viewport_size


def _matches(page, count):
    text = page.locator("#matches").inner_text()
    assert re.search(rf"(?<!\d){count}(?!\d)", text), (count, text)


def _paged(page, expected):
    """Walk through every page in the selected architecture, including the short last page."""
    _matches(page, len(expected))
    ui = page.locator
    observed = []
    for start in range(0, len(expected), 10):
        rows = ui("#list li").evaluate_all("""rows => rows.map(li => [
            li.querySelector('strong').textContent,li.querySelector('small').textContent,
            [...li.querySelectorAll("a")].map(a=>a.getAttribute("href"))
        ])""")
        assert len(rows) == min(10, len(expected) - start)
        assert ui("#prev").is_disabled() == (start == 0)
        assert ui("#next").is_disabled() == (start + len(rows) == len(expected))
        _fits(page)
        observed.extend(rows)
        if ui("#next").is_enabled():
            ui("#next").click()
    assert observed == [[row["name"], row["version"], ["grader/" + p for p in row["notices"]]]
                        for row in expected]
    ui("#prev").click()
    assert ui("#next").is_enabled()


def _search(page, screens, name, folder, allowed, edition):
    ui = page.locator
    ui("nav a[href='#notices']").click()
    assert page.url.endswith("#notices")
    ui("#group").select_option("grader-vendor")
    _matches(page, 18)
    assert ui("#list li").count() == 10 and ui("#prev").is_disabled()
    ui("#next").click()
    assert ui("#list li").count() == 8 and ui("#next").is_disabled()
    ui("#prev").click()
    assert ui("#list li").count() == 10
    ui("#reset").click()
    assert ui("#group").input_value() == ""
    _matches(page, 126)
    ui("#query").fill("openssl")
    rows = ui("#list li").all_inner_texts()
    assert rows and all("openssl" in text.lower() for text in rows)
    _matches(page, len(rows))
    _fits(page)
    if screens:
        ui("#notices").evaluate("el=>el.scrollIntoView()")
        page.screenshot(path=screens / f"search-{name}.png")
    if name == "1366-light":
        _open_files(page, folder, allowed, edition)
    ui("#query").fill("autograde-impossible-synthetic-name")
    _matches(page, 0)
    assert not ui("#list li a").count()
    ui("#reset").click()
    _matches(page, 126)
    assert ui("#query").input_value() == ""
    assert ui("#list li").count() == 10 and ui("#prev").is_disabled()


def _environment(page, data, edition, platform):
    ui = page.locator
    ui("#edition").select_option(edition)
    ui("#platform").select_option(platform)
    key = edition + "/" + platform
    env = data["environments"][key]
    arch = platform.split("-")[1]
    runner = data["graders"][arch]
    assert env["arch"] == arch and runner["components"] == 126
    assert env["reference_count"] == (241 if edition == "standard" else 249)
    summary = ui("#summary").inner_text()
    assert str(env["reference_count"]) in summary and "126" in summary, summary
    assert ui("#files .file").count() == 4
    assert ui('#files input[type="file"]').count() == 4
    names = [runner["name"], *(item["name"] for item in data["packages"].values())]
    assert all(label in ui("#files").text_content() for label in names)
    assert "server/" + env["server"] == ui("#archive").text_content()
    assert all(str(x) in ui("#versions").text_content() for x in (arch, runner["python"], runner["pip"]))
    for field in ("#commands", "#fingerprints"):
        assert not ui(field).evaluate("el=>el.open")
        ui(field + " summary").click()
    assert runner["runner_image"] == ui("#ref").text_content()
    assert runner["name"] in ui("#check").text_content()
    assert env["kit_sha256"] == ui("#serverHash").text_content()
    assert env["transfer_sha256"] == ui("#dependencyHash").text_content()
    _matches(page, 126)
    _fits(page)
    with page.expect_download() as event:
        ui("#save").click()
    download = event.value
    assert download.suggested_filename.endswith(".json")
    record = json.loads(download.path().read_bytes())
    assert record["schema"] == "autograde.distribution-check.v1"
    assert record["environment"] == key and record["release"] == data["release"]
    assert record["server"] == data["server"]
    assert record["server_kit_sha256"] == env["kit_sha256"]
    assert record["grader_manifest_sha256"] == runner["manifest_sha256"]
    assert record["files"] == {
        role: dict(expected=item["name"], expected_sha256=item["sha256"], result="unchecked")
        for role, item in dict(data["packages"], grader=runner).items()
    }
    for flag in ("signed", "production_approved", "publisher_verified", "live_host_inspected", "license_review_complete"):
        assert record[flag] is False
    download.delete()


def _inspection(page, folder, allowed, edition, platform):
    key = edition + "/" + platform
    target = _local(folder, "server/CHECK.html").as_uri()
    link = page.locator("#inspection")
    assert link.get_attribute("href") == "server/CHECK.html#" + key
    assert link.get_attribute("target") == "_blank"
    assert {"noopener", "noreferrer"} <= set(link.get_attribute("rel").split())
    allowed.update((target, target + "#" + key))
    before = page.url
    with page.expect_popup() as event:
        link.click()
    with event.value as check:
        check.wait_for_load_state("load")
        assert check.url == target + "#" + key and not check.evaluate("!!window.opener")
        assert check.locator("#edition").input_value() == edition
        assert check.locator("#machine").input_value() == platform
        _fits(check)
        # Cover both return links in both the header and footer. Resolve these
        # destinations independently, without accepting general parent paths.
        step = CONFIGS.index((edition, platform))
        region = "nav" if step < 2 else "footer"
        parent = bool(step % 2)
        href = "../START.html" if parent else "START.html"
        destination = _local(folder, "START.html" if parent else "server/START.html").as_uri()
        allowed.add(destination)
        check.locator(f'{region} a[href="{href}"]').click()
        check.wait_for_url(destination)
        assert check.locator("#inspection" if parent else "#entries").is_visible()
    assert page.url == before
    assert page.locator("#edition").input_value() == edition and page.locator("#platform").input_value() == platform


def check(folder, screens=None, *, edition=EDITIONS[0]):
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled.")
    data = _load(folder, edition=edition)
    if screens is not None:
        assert screens.resolve() == screens.absolute() and not screens.resolve().is_relative_to(folder)
        screens.mkdir(mode=0o700)
    href = (folder / "START.html").as_uri()
    errors, visited = [], set()
    with TemporaryDirectory(prefix="ag-distribution-ui-") as work, sync_playwright() as pw:
        with pw.chromium.launch(channel="chrome", downloads_path=work, chromium_sandbox=True) as browser:
            for width in WIDTHS:
                backgrounds = set()
                for theme in ("light", "dark"):
                    name = f"{width}-{theme}"
                    with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                             color_scheme=theme, viewport={"width": width, "height": 880}) as ctx:
                        allowed = {href}
                        ctx.set_default_timeout(4000)
                        ctx.on("weberror", lambda event: errors.append(str(event.error)))
                        ctx.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                        ctx.on("request", lambda req: errors.append("unexpected request")
                               if req.url not in allowed and not req.url.startswith("blob:") else None)
                        page = ctx.new_page()
                        page.goto(href)
                        assert not errors, errors
                        backgrounds.add(page.evaluate("getComputedStyle(document.body).backgroundColor"))
                        _links(page, folder)
                        assert page.locator("#list li").count() == 10
                        _fits(page)
                        if screens:
                            page.screenshot(path=screens / f"start-{name}.png")
                        page.locator("#review details summary").click()
                        _fits(page)
                        for server_edition, platform in CONFIGS:
                            _environment(page, data, server_edition, platform)
                            if edition == pins.RELEASE and name == "1366-light":
                                _inspection(page, folder, allowed, server_edition, platform)
                            arch = platform.split("-")[1]
                            if arch not in visited:
                                rows = [r for r in data["entries"] if arch in r["targets"]]
                                assert len(rows) == 126
                                _paged(page, rows)
                                page.locator("#reset").click()
                                visited.add(arch)
                        _search(page, screens, name, folder, allowed, edition)
                        _links(page, folder)
                        page.locator("footer a").click()
                        assert page.url == href + "#top" and len(ctx.pages) == 1
                        assert not errors, errors
                assert len(backgrounds) == 2, "dark and light backgrounds must differ"
            assert visited == {"amd64", "arm64"}
            print(json.dumps(dict(passed=True, offline=True, chrome=browser.version, widths=WIDTHS,
                                  themes=["light", "dark"], environments=len(CONFIGS),
                                  release=edition, grader_rows_checked=2 * 126,
                                  new_tabs=14 if edition == pins.RELEASE else 9, downloads=2,
                                  saved_json=2 * len(WIDTHS) * len(CONFIGS))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--edition", choices=EDITIONS, default=EDITIONS[0])
    options = parser.parse_args()
    check(options.folder.resolve(strict=True), options.screens, edition=options.edition)
