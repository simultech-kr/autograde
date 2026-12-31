"""Exercise the offline Classroom dependency explorer against its six on-disk inventories."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright


WIDTHS = (1366, 360)
THEMES = ("light", "dark")
PROFILES = [edition + "/" + target for edition in ("standard", "google")
            for target in ("ubuntu-amd64", "ubuntu-arm64", "macos-arm64")]
NEXT = "component-0056"
SERVER = "component-0261"


def flatten(rows):
    for row in rows:
        yield row
        yield from flatten(row.get("components", []))


def check_layout(page):
    overflow = page.evaluate("""() => {
        const nodes = [document.documentElement, ...document.querySelectorAll(
          '#results, #details, #uses, #usedBy, #notices, #name, #profile, #group, button, a')];
        return nodes.filter(e => e.clientWidth && e.scrollWidth > e.clientWidth + 1)
          .map(e => [e.id || e.dataset.ref || e.tagName, e.scrollWidth-e.clientWidth]).slice(0, 4);
    }""")
    assert not overflow, (page.viewport_size, overflow)


def local(root, url):
    parsed = urlsplit(url)
    assert parsed.scheme == "file" and not (parsed.netloc or parsed.query or parsed.fragment)
    path = Path(unquote(parsed.path))
    assert path.is_relative_to(root) and path.resolve(strict=True) == path and path.is_file()
    return path


def verify_anchor(page, root, selector, filename):
    link = page.locator(selector)
    expect(link).to_be_visible()
    # Chrome ignores the download attribute between distinct file:// origins.
    # A valid href alone cannot prove that clicking leaves the explorer open.
    before = page.url
    with page.expect_download() as event:
        link.click()
    item = event.value
    try:
        assert item.failure() is None and item.suggested_filename == filename
        raw = item.path().read_bytes()
        assert raw == (root / filename).read_bytes() and page.url == before
        return raw
    finally:
        item.delete()


def notices(page, root, node):
    pins = {p["value"] for p in node["properties"]
            if p["name"] in ("autograde:prior-notice-sha256", "autograde:notice_sha256")}
    links = page.locator("#notices a").evaluate_all("as => as.map(a => a.href)")
    assert pins and len(links) == len(pins)
    for url in links:
        path = local(root, url)
        assert path.parent == root / "notices" and path.suffix == ".txt"
        pin = sha256(path.read_bytes()).hexdigest()
        assert path.stem == pin
        pins.remove(pin)
    assert not pins
    return len(links)


def result_count(page, count):
    expect(page.locator("#count")).to_have_text(re.compile(rf"(?<!\d){count}(?!\d)"))


def navigation(page, data):
    for menu, label, group, count in (("reviews", "검토 필요", "pending", "pending"),
                                      ("browse", "구성 탐색", "all", "components")):
        # Force a non-empty filter before each menu action, including the
        # second click where the browser fragment already points at #explore.
        page.locator("#query").fill("no-such-component-autograde")
        result_count(page, 0)
        page.get_by_role("link", name=label, exact=True).click()
        expect(page.locator("nav a[aria-current]")).to_have_count(1)
        expect(page.locator("#" + menu)).to_have_attribute("aria-current", "location")
        expect(page.locator("#group")).to_have_value(group)
        expect(page.locator("#query")).to_have_value("")
        result_count(page, data[count])
        check_layout(page)


def select(page, group, query, ref):
    page.locator("#query").fill("")
    page.locator("#group").select_option(group)
    page.locator("#query").fill(query)
    row = page.locator(f'#results button[data-ref="{ref}"]')
    expect(row).to_be_visible()
    row.click()


def graph(page, nodes, edges, ref):
    expect(page.locator("#details #name")).to_contain_text(nodes[ref]["name"])
    for selector, expected in (("#uses", edges[ref]),
                               ("#usedBy", [p for p, deps in edges.items() if ref in deps])):
        found = page.locator(selector + " button[data-ref]").evaluate_all("bs => bs.map(b => b.dataset.ref)")
        assert sorted(found) == sorted(expected), (ref, selector, expected, found)
    check_layout(page)


def follow(page, nodes, edges, ref):
    graph(page, nodes, edges, ref)
    query, group = page.locator("#query"), page.locator("#group")
    original = query.input_value(), group.input_value(), page.locator("#count").inner_text()
    assert original[0] and original[1] != "all"
    child = page.locator("#uses button[data-ref]").first
    target = child.get_attribute("data-ref")
    assert target in edges[ref]
    child.click()
    graph(page, nodes, edges, target)
    if original[1] == "pending":
        expect(query).to_have_value("")
        expect(group).to_have_value("python")
    page.locator("#back").click()
    graph(page, nodes, edges, ref)
    expect(query).to_have_value(original[0])
    expect(group).to_have_value(original[1])
    expect(page.locator("#count")).to_have_text(original[2])
    expect(page.locator("#results [aria-current]")).to_have_attribute("data-ref", ref)


def check(root, output):
    raw = (root / "summary.json").read_bytes()
    summary = json.loads(raw)
    assert summary["schema"] == "autograde.classroom-dependencies.v1"
    assert summary["schema_checked"] and summary["internal_only"] and not summary["production_approved"]
    profiles = summary["profiles"]
    assert set(profiles) == set(PROFILES)
    assert not output.is_relative_to(root) and output.parent.resolve(strict=True) == output.parent
    output.mkdir(mode=0o700)
    issues, links = [], 0
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        context = browser.new_context(offline=True, locale="ko-KR", service_workers="block")
        context.on("request", lambda r: issues.append("external") if not r.url.startswith(("file:", "blob:")) else None)
        page = context.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda _: issues.append("script"))
        page.on("console", lambda m: issues.append("console") if m.type == "error" else None)
        page.on("websocket", lambda _: issues.append("websocket"))
        page.goto((root / "START.html").as_uri())
        profile, group, query = (page.locator("#" + i) for i in ("profile", "group", "query"))
        assert profile.input_value() == PROFILES[0]
        expect(page.locator("#details #name")).to_contain_text("next")
        for combo, values in ((profile, PROFILES), (group, ["all", "npm", "python", "debian", "other", "pending"])):
            assert sorted(combo.locator("option").evaluate_all("os => os.map(o => o.value)")) == sorted(values)

        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 860})
                for key in PROFILES:
                    query.fill("")
                    group.select_option("all")
                    profile.select_option(key)
                    result_count(page, profiles[key]["components"])
                    for selector, field in (("#total", "components"), ("#connections", "connections"), ("#pending", "pending")):
                        expect(page.locator(selector)).to_contain_text(str(profiles[key][field]))
                    check_layout(page)
                    if key == PROFILES[0] and theme == "light" and width == 1366:
                        page.evaluate("window.scrollTo(0,0)")
                        page.screenshot(path=output / "overview-1366.png")
                    group.select_option("other")
                    result_count(page, profiles[key]["components"] - profiles[key]["inspected"])
                    navigation(page, profiles[key])
                select(page, "npm", "next", NEXT)
                page.locator("#query").fill("no-such-component-autograde")
                result_count(page, 0)
                expect(page.locator("#results button[data-ref]")).to_have_count(0)
                check_layout(page)

        for index, key in enumerate(PROFILES):
            width = WIDTHS[index % 2]
            page.set_viewport_size({"width": width, "height": 860})
            page.emulate_media(color_scheme=THEMES[index % 2])
            query.fill("")
            group.select_option("all")
            profile.select_option(key)
            stem = key.replace("/", "-")
            cdx = verify_anchor(page, root, "#bom", stem + ".cdx.json")
            exceptions = verify_anchor(page, root, "#excluded", stem + ".excluded.json")
            assert verify_anchor(page, root, "#summary", "summary.json") == raw
            assert sha256(cdx).hexdigest() == profiles[key]["bom_sha256"]
            assert sha256(exceptions).hexdigest() == profiles[key]["excluded_sha256"]
            bom, exclusions = json.loads(cdx), json.loads(exceptions)
            assert exclusions["profile"] == key and exclusions["zip_sha256"] == profiles[key]["zip_sha256"]
            assert bom["metadata"]["component"]["hashes"] == [{"alg": "SHA-256", "content": exclusions["zip_sha256"]}]
            nodes = {n["bom-ref"]: n for n in flatten(bom["components"])}
            edges = {e["ref"]: e["dependsOn"] for e in bom["dependencies"]}
            assert len(nodes) == profiles[key]["components"]
            assert sum(map(len, edges.values())) == profiles[key]["connections"]
            select(page, "npm", "next", NEXT)
            follow(page, nodes, edges, NEXT)
            links += notices(page, root, nodes[NEXT])
            select(page, "pending", SERVER, SERVER)
            follow(page, nodes, edges, SERVER)
            select(page, "python", "school-autograde", SERVER)
            follow(page, nodes, edges, SERVER)
            if index == 1:
                page.locator("#details").evaluate("el => el.scrollIntoView({block:'start'})")
                page.screenshot(path=output / "python-dark-360.png")
            ref = key.rsplit("-", 1)[1] + ":debian:base-files"
            select(page, "debian", "base-files", ref)
            assert nodes[edges[ref][0]]["name"] == "mawk"
            follow(page, nodes, edges, ref)
            links += notices(page, root, nodes[ref])
        assert not issues, issues
        context.close()

    result = dict(chrome=version, offline=True, release=summary["release"], summary_sha256=sha256(raw).hexdigest(),
                  widths=WIDTHS, themes=THEMES, profiles=len(PROFILES),
                  profile_layouts=len(WIDTHS) * len(THEMES) * len(PROFILES),
                  menu_clicks=2 * len(WIDTHS) * len(THEMES) * len(PROFILES),
                  verified_export_targets=2 * len(PROFILES) + 1, actual_downloads=3 * len(PROFILES),
                  notice_hash_checks=links, dependency_roundtrips=4 * len(PROFILES),
                  errors=issues, production_approved=False)
    (output / "browser.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    check(args.folder.resolve(strict=True), args.output.absolute())
