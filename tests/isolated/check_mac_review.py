"""Check the extracted R10.16 Mac REVIEW.html with local Chrome, offline.

python3.12 -IB tests/isolated/check_mac_review.py path/to/REVIEW.html --report new.json --screens new-dir
Use only the synthetic QA release. No student records or institutional credentials are needed.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
STATIC = {"verification/live.json", "verification/library.json", "verification/offline.json",
          "report.json", "SBOM.cdx.json", "SHA256SUMS"}
SAMPLE = "@vscode/fs-copyfile"
NOTICE = "notices/ide-sources/text/305bd7728b695e8748f53cba862c8000ca1d60ab7db87d0ac98931e695dec247.txt"
PROFILES = (("desktop", 1400, 980, "light"), ("mobile", 390, 844, "light"), ("dark", 820, 1050, "dark"))


def stage(review, work):
    """Check paths, bytes and source template before opening an isolated copy."""
    assert review.name == "REVIEW.html"
    root = review.parent.resolve(strict=True)

    def read(name, limit):
        path = root / name
        assert path.resolve(strict=True) == path and path.is_file() and 0 < path.stat().st_size <= limit, name
        return path.read_bytes()

    manifest = read("SHA256SUMS", 256 << 10)
    left = 80 << 20
    paths = set()
    for line in manifest.decode("ascii").splitlines():
        digest, name = line.split("  ")
        assert name in STATIC - {"SHA256SUMS"} | {"REVIEW.html"} or re.fullmatch(
            r"(notices|verification)/[A-Za-z0-9_+./-]+\.(json|txt)", name), name
        assert not set(name.split("/")) & {"", ".", ".."} and name not in paths, name
        paths.add(name)
        raw = read(name, left)
        left -= len(raw)
        assert sha256(raw).hexdigest() == digest, name
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    (work / "SHA256SUMS").write_bytes(manifest)
    assert STATIC - {"SHA256SUMS"} <= paths
    report = json.loads((work / "report.json").read_bytes())
    rendered = runpy.run_path(str(ROOT / "scripts/build_instructor_release_review.py"))["render"](report)
    assert rendered == (work / "REVIEW.html").read_bytes()
    assert set(re.findall(r'<a href="([^"]+)"', rendered.decode())) == STATIC
    rows = report["rows"]
    assert len(rows) == report["component_count"] == 1423
    assert sum(bool(r["attention"]) for r in rows) == report["priority_count"] == 26
    links = [link for row in rows for link in row["links"]] + report["unassigned"]
    notices = {name for _, name in links}
    assert len(notices) == report["notice_count"] == 682
    assert notices == {name for name in paths if name.endswith(".txt")} - {"notices/ides/priority.txt"}
    assert all(name.startswith("notices/") for name in notices)
    samples = [row for row in rows if row["name"] == SAMPLE]
    assert len(samples) == 2 and len({row["location"] for row in samples}) == 2
    assert all([url for _, url in row["links"]] == [NOTICE] for row in samples)
    assert sha256((work / NOTICE).read_bytes()).hexdigest() == Path(NOTICE).stem
    return report, dict(review_sha256=sha256(rendered).hexdigest(), checked_files=len(paths),
                        links=len(links) + len(STATIC), rows=len(rows), priority=26, notices=len(notices))


def fits(page):
    assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
        [...document.querySelectorAll('dialog[open]')].every(d => d.scrollWidth <= d.clientWidth &&
            d.getBoundingClientRect().left >= 0 && d.getBoundingClientRect().right <= innerWidth)"""), page.viewport_size


def hrefs(locator):
    return locator.evaluate_all("list => list.map(a => a.getAttribute('href'))")


def exercise(context, work, report, screenshot, scheme):
    page = context.new_page()
    page.goto((work / "REVIEW.html").as_uri())
    get = page.locator
    for name, value in (("row", "1,423"), ("component", "1,423"), ("priority", "26"), ("doc", "682")):
        expect(get("#" + name + "Count")).to_have_text(value)
    assert page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") == (scheme == "dark")
    expect(get("#rows tr")).to_have_count(12)
    expect(get("#result")).to_have_text("1,423개 중 1–12개")
    expect(get("#page")).to_have_text("1 / 119")
    expect(get("#prev")).to_be_disabled()
    fits(page)
    page.screenshot(path=screenshot, animations="disabled")

    get("#jumpPriority").click()
    expect(get("#priority")).to_be_focused()
    expect(get("#priority")).to_have_attribute("aria-pressed", "true")
    expect(get("#result")).to_have_text("26개 중 1–12개")
    expect(get("#rows .flag")).to_have_count(12)
    get("#next").click()
    expect(get("#result")).to_have_text("26개 중 13–24개")
    get("#next").click()
    expect(get("#rows tr")).to_have_count(2)
    expect(get("#next")).to_be_disabled()
    get("#prev").click()
    expect(get("#page")).to_have_text("2 / 3")
    get("#priority").click()
    get("#group").select_option("Mac 학생 IDE")
    expect(get("#result")).to_have_text("1,221개 중 1–12개")
    get("#issue").select_option("파일 차이")
    expect(get("#result")).to_have_text("2개 중 1–2개")
    get("#query").fill(SAMPLE)
    expect(get("#rows tr")).to_have_count(2)
    fits(page)
    samples = [row for row in report["rows"] if row["name"] == SAMPLE]
    for index, row in enumerate(samples):
        button = get("#rows .detail").nth(index)
        button.click()
        expect(get("#details")).to_be_visible()
        expect(get("#itemTitle")).to_have_text(SAMPLE)
        for field in ("location", "version", "group", "status"):
            expect(get("#info")).to_contain_text(row[field])
        fits(page)
        link = get("#docs a")
        expect(link).to_have_attribute("href", NOTICE)
        expect(link).to_have_attribute("target", "_blank")
        expect(link).to_have_attribute("rel", "noopener noreferrer")
        if index == 0:
            with context.expect_page() as opened:
                link.click()
            notice = opened.value
            notice.wait_for_url((work / NOTICE).as_uri())
            expect(notice.locator("body")).to_contain_text("MIT License")
            notice.close()
            get("#close").click()
        else:
            page.keyboard.press("Escape")
        expect(get("#details")).to_be_hidden()
        expect(button).to_be_focused()

    get('[data-view="artifacts"]').click()
    expect(get("#catalog")).to_be_hidden()
    expect(get("#downloads .file")).to_have_count(6)
    get("#artifacts summary").click()
    expect(get("#contents .file")).to_have_count(18)
    expect(get("#contents .file").first).to_be_visible()
    fits(page)
    get('[data-view="validation"]').click()
    expect(get("#scores li")).to_have_text([
        f"{row['title']} · 첫 제출 {row['first']}점 → 재제출 100점" for row in report["scores"]
    ])
    assert len(report["scores"]) == 4 and set(hrefs(get("#validation a"))) == STATIC
    fits(page)
    get('[data-view="catalog"]').click()
    expect(get("#query")).to_have_value(SAMPLE)
    expect(get("#issue")).to_have_value("파일 차이")
    expect(get("#group")).to_have_value("Mac 학생 IDE")
    expect(get("#rows tr")).to_have_count(2)
    get("#query").fill("QA_NO_SUCH_COMPONENT")
    expect(get("#result")).to_have_text("검색 결과 0개")
    expect(get("#empty")).to_be_visible()
    expect(get("#pager")).to_be_hidden()
    get("#reset").click()
    for selector in ("#query", "#issue", "#group"):
        expect(get(selector)).to_have_value("")
    expect(get("#query")).to_be_focused()
    expect(get("#priority")).to_have_attribute("aria-pressed", "false")
    expect(get("#result")).to_have_text("1,423개 중 1–12개")
    get("#extraLabel").click()
    assert hrefs(get("#extraDocs a")) == [name for _, name in report["unassigned"]]
    fits(page)


def run(review, screens):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    with TemporaryDirectory(prefix="ag-review-") as temp:
        work = Path(temp).resolve()
        report, summary = stage(review, work)
        screens.mkdir(mode=0o700)
        allowed = {(work / name).as_uri() for name in ("REVIEW.html", NOTICE)}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            profiles = []
            for label, width, height, scheme in PROFILES:
                errors = []
                with browser.new_context(offline=True, service_workers="block", accept_downloads=False, locale="ko-KR",
                                         color_scheme=scheme, viewport={"width": width, "height": height}) as context:
                    context.set_default_timeout(8000)
                    context.on("request", lambda req: errors.append("unexpected request") if req.url not in allowed else None)
                    context.on("weberror", lambda _: errors.append("browser error"))
                    context.on("page", lambda p: p.on("websocket", lambda _: errors.append("unexpected socket")))
                    exercise(context, work, report, screens / (label + ".png"), scheme)
                    assert len(context.pages) == 1
                assert not errors, (label, errors)
                profiles.append(dict(name=label, width=width, height=height, scheme=scheme))
            summary.update(chrome=browser.version, profiles=profiles, offline=True, unexpected_requests=0)
            browser.close()
    return dict(ok=True, release=report["release"], production_approved=False, **summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("review", type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--screens", required=True, type=Path)
    args = parser.parse_args()
    if os.path.lexists(args.report) or os.path.lexists(args.screens) or args.report.resolve() == args.screens.resolve():
        parser.error("Use a new report path and screenshot directory")
    result = run(args.review, args.screens)
    with args.report.open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(json.dumps(result, ensure_ascii=False))
