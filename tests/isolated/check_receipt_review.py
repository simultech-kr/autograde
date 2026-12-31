"""Check the packaged installation inventory and review desk in offline Chrome, read-only."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
try:
    import check_readiness_review as desk
    from scripts import build_readiness_evidence, build_receipt_review, classroom_operations
    from scripts import build_classroom_receiving as intake, portal_review_reference as portal
    from scripts import build_portal_distribution as current
finally:
    del sys.path[:2]


USES = {"": 261, "reference": 254, "test": 5, "optional": 2, "replaced": 1}
WIDTHS = (320, 1366)
EDITIONS = (build_receipt_review.RELEASE, portal.RELEASE)


def _local(folder, path):
    file = folder / path
    assert not Path(path).is_absolute() and file.is_relative_to(folder)
    assert file.resolve(strict=True) == file and file.is_file(), path
    return file


def _read(folder, *, edition=EDITIONS[0]):
    """Run only repository templates, with their CSP, and verify the join on evidence IDs."""
    raw = _local(folder, "report.json").read_bytes()
    inventory = json.loads(raw)
    scopes = json.loads(_local(folder, "scope.json").read_bytes())
    report = json.loads(_local(folder, "rows.json").read_bytes())
    assert edition in EDITIONS and inventory["release"] == scopes["release"] == report["release"] == edition
    if edition == portal.RELEASE:
        assert sha256(raw).hexdigest() == portal.REPORT
        assert scopes["review_targets_sha256"] == portal.INDEX
        assert scopes["comparison_tool_sha256"] == portal.TOOL
        assert sha256(_local(folder, "review-targets.json").read_bytes()).hexdigest() == portal.INDEX
        assert sha256(_local(folder, "browser-sources.json").read_bytes()).hexdigest() == portal.BROWSER
        assert inventory["opening_sha256"] == intake.UPDATE_PIN[1]
        assert report["pair_sha256"] == {intake.UPDATE: intake.UPDATE_PIN[1]}
        comparison = json.loads(_local(folder, "comparison.json").read_bytes())
        assert comparison["release"] == edition and comparison["tool"] == portal.TOOL
        assert comparison["report_sha256"] == portal.INDEX
        assert _local(folder, "CHECK.html").read_bytes() == current.render_check(comparison)
        assert sha256(_local(folder, "Autograde-Compare.pyz").read_bytes()).hexdigest() == portal.TOOL
        _local(folder, "README.md")
        for name, digest in current.LIBNSGIF.items():
            assert sha256(_local(folder, "native/" + name).read_bytes()).hexdigest() == digest
        native = [row for row in report["rows"] if row["name"].startswith("@img/sharp-libvips-")]
        assert len(native) == 2
        for row in native:
            assert {"native/" + key for key in current.LIBNSGIF} <= {link["path"] for link in row["links"]}
    else:
        assert scopes["review_targets_sha256"] == classroom_operations.RECEIPT_INDEX
    assert scopes["report_sha256"] == report["report_sha256"] == sha256(raw).hexdigest()
    for data in (inventory, scopes, report):
        assert data["production_approved"] is False and data["license_review_complete"] is False
    assert _local(folder, "START.html").read_bytes() == build_receipt_review.render(inventory, scopes)
    assert _local(folder, "review.html").read_bytes() == build_readiness_evidence._render(report)
    flagged = {r["evidence"]: r for r in inventory["components"] if r["issues"]}
    assert len(flagged) == len(report["rows"]) == len({r["id"] for r in report["rows"]}) == 36
    supplements = {f"supplements/{k}-notices.zip": pin for k, pin in build_receipt_review.PARTS.items()}
    for path, pin in supplements.items():
        assert sha256(_local(folder, path).read_bytes()).hexdigest() == pin
    for row in report["rows"]:
        original = flagged[row["id"]]
        assert all(row[k] == original[k] for k in ("name", "version", "group", "targets"))
        for link in row["links"]:
            if link["path"] not in supplements:
                assert _local(folder, link["path"]).suffix.lower() in {".json", ".txt", ".md", ".csv"}
    return inventory, scopes, report


def _fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("summary:visible, button:visible, select:visible, input:visible, a:visible").evaluate_all(
        "els=>els.every(el=>el.getBoundingClientRect().height>=44)")


def _entries(page, folder, rows, *, edition=EDITIONS[0]):
    """Check every row, including same-name components that have different review records."""
    entries = page.locator("#entries details").evaluate_all("""els=>els.map(el=>({
        name:el.querySelector('summary span').firstChild.textContent,
        links:[...el.querySelectorAll('a')].map(a=>a.getAttribute('href'))
    }))""")
    for entry, row in zip(entries, rows, strict=True):
        assert entry["name"] == row["name"]
        links = [unquote(href) for href in entry["links"]]
        expected = ["review.html#" + row["evidence"]] if row["issues"] else []
        assert [href for href in links if href.startswith("review.html")] == expected
        assert [href for href in links if href.startswith("notices/")] == row["notices"]
    for href in set(page.locator("a").evaluate_all("els=>els.map(a=>a.getAttribute('href'))")):
        url = urlsplit(href)
        assert not (url.netloc or url.scheme or url.query), href
        if edition == portal.RELEASE and href == "../START.html":
            _local(folder.parent, "START.html")
        else:
            _local(folder, unquote(url.path))
    if edition == portal.RELEASE:
        assert page.locator('a[href="CHECK.html"]').is_visible()
        assert page.locator('a[href="../START.html"]').is_visible()
    # With file:// Chrome can render JSON in the tab and ignore download names.
    # Require the actual ZIP names to distinguish installation editions.
    assert page.locator('a[download][href$=".json"]').count() == 0
    downloads = page.locator('a[download][href$=".csv"], a[download][href$=".zip"]').all()
    assert len(downloads) == 8
    for link in downloads:
        path = _local(folder, link.get_attribute("href"))
        with page.expect_download() as download:
            link.click()
        assert download.value.suggested_filename == path.name
        assert download.value.path().read_bytes() == path.read_bytes(), path


def _visible(page, count):
    indexes = page.locator("#entries details").evaluate_all(
        "els=>els.flatMap((el,i)=>el.hidden?[]:[i])")
    assert len(indexes) == count, (len(indexes), count)
    assert page.locator("#empty").is_visible() is (count == 0)
    return set(indexes)


def _filters(page, rows, scopes):
    get = page.locator
    seen = {}
    for value, count in USES.items():
        get("#use").select_option(value)
        seen[value] = _visible(page, count)
        allowed = {value, "replaced"} if value == "reference" else {value}
        assert seen[value] == {i for i in range(len(rows))
                               if not value or scopes["usage"][f"component-{i+1:04}"] in allowed}
    assert seen["reference"] | seen["test"] | seen["optional"] == seen[""]
    assert seen["replaced"] <= seen["reference"]
    replaced, = seen["replaced"]
    assert rows[replaced]["name"] == "semver" and rows[replaced]["group"] == "npm-nested"
    assert get("#entries summary").nth(replaced).locator("span").nth(1).inner_text() == "7.3.2 → 7.8.6"
    get("#search").fill("7.8.6")
    assert _visible(page, 1) == seen["replaced"]
    get("#search").fill("  SeMvEr  ")
    assert _visible(page, 1) == seen["replaced"]
    get("#use").select_option("")
    assert _visible(page, 2) == {i for i, r in enumerate(rows) if r["name"] == "semver"}
    get("#search").fill("unavailable-" + "z"*50)
    _visible(page, 0)
    get("#reset").click()
    assert get("#search").evaluate("el=>el===document.activeElement")
    for key, field, size in (("notice", "notices", 6), ("version", "version", 8)):
        get("#issue").select_option(key)
        assert _visible(page, size) == {i for i, row in enumerate(rows) if not row[field]}
    for edition, count in (("google", 256), ("standard", 248)):
        get("#edition").select_option(edition)
        for target in ("macos-arm64", "ubuntu-amd64"):
            get("#target").select_option(target)
            get("#issue").select_option("")
            get("#use").select_option("")
            key = edition + "/" + target
            match = {i for i, row in enumerate(rows) if key in row["targets"]}
            assert _visible(page, count) == match
            assert get("#status").inner_text() == f"{count}개 표시 · 설치 기준 {count-7}개 · 추가 확인 32개"
            assert get("#supplements a").get_attribute("href") == f"inventory/{edition}-{target}.zip"
            get("#use").select_option("reference")
            included = _visible(page, count - 7)
            assert included == match & seen["reference"]
            assert {f"component-{i+1:04}" for i in included} == set(scopes["environments"][key]["reference_components"])
            get("#issue").select_option("review")
            assert _visible(page, 32) == {i for i in match if rows[i]["issues"]}
            get("#use").select_option("test")
            _visible(page, 0)
    get("#reset").click()
    assert all(get("#"+key).input_value() == "" for key in ("search", "edition", "target", "issue", "use"))
    _visible(page, len(rows))


def _handoff(page, report):
    """Follow both client-only links by keyboard. The name alone cannot identify either item."""
    duplicates = [row for row in report["rows"] if row["name"] == "client-only"]
    assert len(duplicates) == len(WIDTHS)
    for row, width, theme in zip(duplicates, WIDTHS, ("dark", "light"), strict=True):
        page.emulate_media(color_scheme=theme)
        page.set_viewport_size({"width": width, "height": 900})
        page.locator("#search").fill(row["name"])
        link = page.locator(f'a[href="review.html#{row["id"]}"]')
        summary = page.locator("#entries details").filter(has=link).locator("summary")
        summary.focus()
        page.keyboard.press("Enter")
        assert link.is_visible()
        _fits(page)
        url = link.evaluate("el=>el.href")
        link.press("Enter")
        page.wait_for_url(url)
        assert page.locator('#list button[aria-current="true"]').get_attribute("value") == row["id"]
        assert page.locator("#name").text_content() == row["name"]
        assert page.locator("#summary").text_content() == row["summary"]
        assert page.locator("#states b").all_text_contents() == ["36", "36", "0", "0"]
        _fits(page)
        page.locator('a[href="START.html"]').click()
        assert page.locator("#entries details").count() == 261
        page.locator("#reset").click()


def check(home, *, edition=EDITIONS[0]):
    folder = home.resolve(strict=True)
    inventory, scopes, report = _read(folder, edition=edition)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        context = browser.new_context(offline=True, service_workers="block", locale="ko-KR")
        context.set_default_timeout(5000)
        context.on("weberror", lambda event: errors.append(str(event.error)))
        context.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        context.on("request", lambda req: errors.append("unexpected request")
                   if urlsplit(req.url).scheme not in ("file", "blob") else None)
        start = context.new_page()
        start.goto((folder / "START.html").as_uri())
        assert start.locator("#release").text_content() == report["release"]
        assert start.locator("#hash").text_content() == inventory["opening_sha256"]
        _entries(start, folder, inventory["components"], edition=edition)
        _filters(start, inventory["components"], scopes)
        _handoff(start, report)
        start.locator('a[href="review.html"]').click()
        review = start
        assert review.url == (folder / "review.html").as_uri()
        assert review.locator("#error").is_hidden()
        assert review.locator("#pin").text_content() == report["report_sha256"]
        desk._display(review, report["rows"])
        rejected = desk._transfer(review, report)
        assert not errors, errors
        print(json.dumps(dict(passed=True, chrome=browser.version, offline=True, release=report["release"],
                              inventory_widths=WIDTHS, review_widths=desk.WIDTHS, uses=USES,
                              rows=len(report["rows"]), links=sum(len(r["links"]) for r in report["rows"]),
                              downloads=8,
                              rejected=rejected, recovered=["JSON", "CSV"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--edition", choices=EDITIONS, default=EDITIONS[0])
    if not __debug__:
        parser.error("Run without -O")
    args = parser.parse_args()
    check(args.home, edition=args.edition)
