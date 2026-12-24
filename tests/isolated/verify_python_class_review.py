"""Verify an extracted, trusted Python classroom evidence kit offline in Chrome."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import stat

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
BUILDER = runpy.run_path(str(ROOT / "scripts/build_python_class_review.py"))
GROUPS = {"학생 실습실", "교수자 서버", "격리 채점기", "pip 내장", "서버 내장 명세"}
SOURCES = {"report.json", "SBOM.cdx.json", "SHA256SUMS"}
NOTICE = re.compile(r"notices/(?:[\w.+-]+/)*[\w.+-]+\.txt", re.ASCII)
WIDTHS = (320, 390, 768, 1024, 1366)


def inspect(page, *, release=BUILDER["RELEASE"]):
    """Check paths and every digest before allowing the browser to read any HTML."""
    assert page.name == "REVIEW.html" and not page.is_symlink()
    base = page.parent
    files = {}
    for file in base.rglob("*"):
        assert not file.is_symlink(), "Unexpected symbolic link"
        if file.is_dir():
            continue
        name = file.relative_to(base).as_posix()
        mode = file.stat().st_mode
        assert stat.S_ISREG(mode) and not mode & 0o111, "Review must contain regular non-executable files"
        assert name in SOURCES | {page.name} or (
            name.startswith("notices/") and file.suffix in (".txt", ".json")), "Unexpected payload"
        assert 0 < file.stat().st_size <= 16 << 20
        data = file.read_bytes()
        assert not data.startswith((b"PK\x03\x04", b"\x1f\x8b", b"\x7fELF", b"MZ")) and b"\0" not in data
        files[name] = data
    expected = {}
    for line in files["SHA256SUMS"].decode("utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        assert match and match[2] not in expected
        expected[match[2]] = match[1]
    assert expected == {name: sha256(data).hexdigest() for name, data in files.items() if name != "SHA256SUMS"}
    report = json.loads(files["report.json"])
    assert report["production_approved"] is report["license_review_complete"] is False
    assert report["release"] == release and len(report["artifacts"]) == 6 and report["limits"]
    pins = {key if key.endswith(".zip") else f"Autograde-Python-{key}.zip": value
            for key, value in BUILDER["REVIEWED_INPUTS"][release].items()}
    assert all(re.fullmatch(r"[a-f0-9]{64}", value) for value in pins.values())
    assert {record["name"]: record["sha256"] for record in report["artifacts"]} == pins
    assert [a["scope"] for a in report["artifacts"]] == ["교수자 전용"] + ["학생 실습"] * 5
    rows = report["rows"]
    assert {r["group"] for r in rows} == GROUPS
    links = Counter(path for row in rows for _, path in row["links"])
    assert links
    assert set(files) == SOURCES | {page.name, report["grader"]["inventory_path"],
                                    report["pip_source"]["review_path"]} | set(links)
    for name in links:
        assert NOTICE.fullmatch(name) and all(p not in (".", "..") for p in name.split("/"))
        assert name in files and files[name].strip()
    bom = json.loads(files["SBOM.cdx.json"])
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.6" and bom["components"]
    assert bom["metadata"]["component"]["version"] == release
    assert bom["compositions"] == [{"aggregate": "incomplete"}]
    assert report["artifacts"][0]["sha256"] in {h["content"] for h in bom["metadata"]["component"]["hashes"]}
    # A rehashed but modified page must not introduce scripts, hidden teacher links or a substituted row.
    render = runpy.run_path(str(ROOT / "scripts/python_class_review_ui.py"))["render"]
    assert render(report, files) == files[page.name]
    return report, links


def layout(page, screenshots):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            assert page.evaluate("""() => {
                const parts = ['html','header','main','.panel','.controls','.buttons','table','.files'];
                return [...document.querySelectorAll(parts.join(','))]
                    .every(node => node.scrollWidth <= node.clientWidth + 1);
            }"""), (width, theme)
            page.screenshot(path=screenshots / f"review-{width}-{theme}.png")


def search(page, rows, screenshots):
    get = page.locator
    shown = get("tbody tr:visible")
    for group, count in Counter(row["group"] for row in rows).items():
        button = get(f'button[data-group="{group}"]')
        button.focus()
        page.keyboard.press("Space")
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(shown).to_have_count(count)
        assert shown.evaluate_all("(nodes,group)=>nodes.every(node=>node.dataset.group===group)", group)
    get('button[data-group=""]').click()
    for status, count in Counter(row["status"] for row in rows).items():
        get("#status").select_option(status)
        expect(shown).to_have_count(count)
        assert shown.evaluate_all("(nodes,status)=>nodes.every(node=>node.dataset.status===status)", status)
    get("#status").select_option("")
    get("#review-focus").click()
    expect(get("#status")).to_have_value("상위 원문")
    expect(shown).to_have_count(sum(r["status"] == "상위 원문" for r in rows))
    get("#reset").click()
    get("#query").fill("격리 채점기")
    expect(shown).to_have_count(sum(r["group"] == "격리 채점기" for r in rows))
    get('button[data-group="학생 실습실"]').click()
    expect(get("#empty")).to_be_visible()
    expect(shown).to_have_count(0)
    get("#reset").focus()
    page.keyboard.press("Enter")
    expect(get("#query")).to_be_focused()
    expect(get("#query")).to_have_value("")
    expect(shown).to_have_count(len(rows))
    get('button[data-group="학생 실습실"]').click()
    get("#query").fill("PYODIDE")
    assert shown.count() > 0
    page.evaluate("window.scrollTo(0, 0)")
    page.screenshot(path=screenshots / "review-search.png")
    page.emulate_media(media="print")
    expect(get("#filters")).to_be_hidden()
    assert len(page.pdf()) > 3000
    page.emulate_media(media="screen")
    get("#reset").click()


def verify(path: Path, screenshots: Path, *, release=BUILDER["RELEASE"]):
    report, links = inspect(path, release=release)
    url = path.as_uri()
    allowed = {url} | {(path.parent / name).as_uri() for name in links}
    errors = []
    screenshots.mkdir(mode=0o700, parents=True, exist_ok=True)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True) as browser:
        for scripted in (True, False):
            with browser.new_context(offline=True, locale="ko-KR", service_workers="block",
                                     java_script_enabled=scripted) as context:
                context.set_default_timeout(6_000)
                context.on("weberror", lambda _: errors.append("page error"))
                context.on("request", lambda r: errors.append("unexpected request") if r.url not in allowed else None)
                page = context.new_page()
                page.on("console", lambda msg: errors.append("console error") if msg.type == "error" else None)
                page.goto(url)
                expect(page.locator("tbody tr:visible")).to_have_count(len(report["rows"]))
                if not scripted:
                    expect(page.locator("#filters")).to_be_hidden()
                    continue
                assert not page.evaluate("navigator.onLine")
                expect(page.locator("#filters")).to_be_visible()
                expect(page.locator(".status")).to_contain_text("출시 승인 전")
                expect(page.locator(".files code")).to_have_text([a["sha256"] for a in report["artifacts"]])
                assert Counter(page.locator(".links a").evaluate_all(
                    "nodes => nodes.map(node => node.getAttribute('href'))")) == links
                assert page.locator(".links a").evaluate_all(
                    "nodes=>nodes.every(a=>a.target==='_blank'&&a.relList.contains('noopener'))")
                assert set(page.locator("a").evaluate_all(
                    "nodes=>nodes.map(node=>node.getAttribute('href'))")) == set(links) | SOURCES | {"#files", "#catalog"}
                page.locator("details:last-child summary").click()
                page.evaluate("window.scrollTo(0, 0)")
                layout(page, screenshots)
                search(page, report["rows"], screenshots)
                anchor = page.locator(".links a").first
                with context.expect_page() as opened:
                    anchor.click()
                tab = opened.value
                tab.wait_for_load_state()
                assert tab.url == (path.parent / anchor.get_attribute("href")).as_uri()
                assert tab.evaluate("window.opener===null") and tab.locator("body").inner_text().strip()
                tab.close()
        assert not errors, errors[:3]
        return dict(ok=True, browser=browser.version, release=report["release"], groups=len(GROUPS),
                    notice_files=len(links), links=sum(links.values()), rows=len(report["rows"]),
                    offline=True, dark_and_light=True, widths=WIDTHS, keyboard=True, print=True, no_script=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=BUILDER["RELEASES"], default=BUILDER["RELEASE"])
    parser.add_argument("--page", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with Python assertions enabled")
    source = args.page.absolute()
    destination = args.screenshots.resolve()
    if destination.is_relative_to(source.parent.resolve()):
        parser.error("Keep screenshots outside the extracted review directory")
    print(json.dumps(verify(source, destination, release=args.release)))
