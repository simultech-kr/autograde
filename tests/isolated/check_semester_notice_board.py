"""Check an independently pinned R10.19 REVIEW-NOTES.html and its local evidence offline."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


REVIEW = "review/REVIEW.html"
REVIEW_PIN = "4052817fc556c97db3f0b5e33820931331c409ccfe7aa63bcdcf9a0287fc1443"
PROFILES = (("desktop", 1366, 900, "light"), ("mobile", 320, 800, "light"), ("dark", 390, 844, "dark"))
GROUPS = {"priority": ("우선 검토", "P", 26), "unassigned": ("미연결 경로", "N", 10)}


def link(item):
    """IDE paths are labels only. Restrict clickable evidence to the two local trees."""
    assert re.fullmatch("[a-f0-9]{64}", item["sha256"])
    source, path = item["source"], item["path"]
    if source == "ide":
        return None
    if source == "review":
        path = "review/" + path.removeprefix("review/")
        assert path.startswith("review/notices/")
    else:
        assert source == "supplement" and path.startswith("evidence/")
    assert re.fullmatch(r"[a-zA-Z0-9_+./-]+\.(txt|json)", path)
    assert not {"", ".", ".."}.intersection(path.split("/"))
    return path


def stage(board, pin, work):
    assert board.name == "REVIEW-NOTES.html"
    root = board.parent.resolve(strict=True)

    def read(name, limit):
        path = root / name
        assert path.resolve(strict=True) == path and path.is_file() and 0 < path.stat().st_size <= limit, name
        return path.read_bytes()

    html = read(board.name, 8 << 20)
    if not re.fullmatch("[0-9a-f]{64}", pin) or sha256(html).hexdigest() != pin:
        raise ValueError("REVIEW-NOTES.html SHA-256 mismatch")
    embedded, = re.findall(rb'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    data = json.loads(embedded)
    assert json.dumps(data, sort_keys=True) == json.dumps(json.loads(read("notes.json", 8 << 20)), sort_keys=True)
    assert data["release"] == "R10.19" and data["production_approved"] is False
    assert data["total"] == len(data["rows"]) == 36
    for key, (group, prefix, count) in GROUPS.items():
        ids = {r["id"] for r in data["rows"] if r["group"] == group}
        assert data[key] == count and ids == {f"{prefix}{i:02d}" for i in range(1, count + 1)}
    (work / board.name).write_bytes(html)
    hashes = {REVIEW: REVIEW_PIN}
    for row in data["rows"]:
        for item in row["evidence"]:
            name = link(item)
            if name:
                assert hashes.setdefault(name, item["sha256"]) == item["sha256"], name
    remaining = 96 << 20
    for name, digest in hashes.items():
        raw = read(name, remaining)
        remaining -= len(raw)
        assert sha256(raw).hexdigest() == digest, name
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    return data, hashes


def follow(page, anchor, path):
    with page.context.expect_page() as opened:
        anchor.click()
    opened.value.wait_for_url(path.as_uri())
    opened.value.close()


def check_details(page, rows, screen, work):
    get = page.locator
    pending = {}
    if work:
        # Open one small file from each tree. Every link is separately checked for bytes and destination.
        for source in ("review", "supplement"):
            choices = (link(f) for row in rows for f in row["evidence"] if f["source"] == source)
            smallest = min(choices, key=lambda name: (work / name).stat().st_size)
            pending[smallest] = work / smallest
    get("#rows button.detail").first.click()
    expect(get("#prev")).to_be_disabled()
    for i, row in enumerate(rows):
        if i:
            get("#next").click()
        expect(get("#position")).to_have_text(f"{i + 1} / {len(rows)}")
        expect(get("#itemTitle")).to_have_text(row["name"])
        for key in ("location", "finding", "action"):
            expect(get("#" + key)).to_have_text(row[key])
        evidence = get("#evidence li:has(.path)").evaluate_all("""items => items.map(item => [
            item.querySelector('.path').textContent, item.querySelector('.hash').textContent,
            item.querySelector('a')?.getAttribute('href') ?? null])""")
        assert evidence == [[f["path"], f["sha256"], link(f)] for f in row["evidence"]], row["id"]
        assert get("#details").evaluate("d => d.scrollWidth <= d.clientWidth"), row["id"]
        if screen and i == 0:
            page.screenshot(path=screen.with_name(f"{screen.stem}-detail.png"))
        for _, _, href in evidence:
            if href in pending:
                follow(page, get(f'#evidence a[href="{href}"]').first, pending.pop(href))
    assert not pending
    expect(get("#next")).to_be_disabled()
    get("#prev").click()
    expect(get("#itemTitle")).to_have_text(rows[-2]["name"])
    page.keyboard.press("Escape")
    expect(get("#details")).to_be_hidden()


def check_export(page, work, row):
    with page.expect_download() as started:
        page.locator("#download").click()
    download = started.value
    assert download.suggested_filename == "Autograde-IDE-Review-R10.19-1.json"
    saved = work / "filtered.json"
    download.save_as(saved)
    assert json.loads(saved.read_bytes()) == dict(release="R10.19", production_approved=False,
                                                 total=36, filtered=1, rows=[row])
    page.emulate_media(media="print")
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    expect(page.locator("main")).to_be_hidden()
    article = page.locator("#paper article")
    expect(article).to_have_count(1)
    expect(article).to_be_visible()
    for value in [row["name"], row["finding"], row["action"], *(f["sha256"] for f in row["evidence"])]:
        expect(article).to_contain_text(value)
    assert re.search(rb"/Type\s*/Page\b", page.pdf(format="A4"))
    page.emulate_media(media="screen")


def exercise(page, board, data, label, scheme, screen):
    work, rows = board.parent, data["rows"]
    page.goto(board.as_uri())
    get = page.locator
    assert page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") == (scheme == "dark")

    def showing(expected):
        assert get("#rows tr").evaluate_all("rows => rows.map(r => r.dataset.id)") == [r["id"] for r in expected]
        expect(get("#result")).to_have_text(f"36개 중 {len(expected)}개 표시")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    showing(rows)
    expect(get("#review")).to_have_attribute("href", REVIEW)
    if screen:
        page.screenshot(path=screen)
    if label == "desktop":
        follow(page, get("#review"), work / REVIEW)
    check_details(page, rows, screen, work if label == "desktop" else None)
    for key, (group, _, _) in GROUPS.items():
        get("#" + key).click()
        expect(get("#group")).to_have_value(group)
        showing([r for r in rows if r["group"] == group])
    get("#group").select_option("")
    for category in sorted({r["category"] for r in rows}):
        get("#category").select_option(category)
        showing([r for r in rows if r["category"] == category])
    get("#reset").click()
    target = next(r for r in rows if any(f["source"] == "supplement" for f in r["evidence"]))
    get("#category").select_option(target["category"])
    get("#group").select_option(target["group"])
    get("#query").fill(target["id"].lower() + " " + target["evidence"][0]["sha256"].upper())
    showing([target])
    if label == "desktop":
        check_export(page, work, target)
    get("#rows button").click()
    expect(get("#position")).to_have_text("1 / 1")
    get("#close").click()
    get("#query").fill("QA_NO_SUCH_NOTICE")
    showing([])
    expect(get("#empty")).to_be_visible()
    for control in ("#print", "#download"):
        expect(get(control)).to_be_disabled()
    get("#reset").click()
    showing(rows)


def run(board, pin, screens=None):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    with TemporaryDirectory(prefix="semester-notices-") as temp:
        work = Path(temp).resolve()
        data, hashes = stage(board, pin, work)
        allowed = {(work / name).as_uri() for name in [board.name, *hashes]}
        if screens:
            screens.mkdir(mode=0o700)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            version = browser.version
            for label, width, height, scheme in PROFILES:
                errors = []
                with browser.new_context(offline=True, service_workers="block", accept_downloads=label == "desktop",
                                         locale="ko-KR", color_scheme=scheme,
                                         viewport={"width": width, "height": height}) as context:
                    context.set_default_timeout(8000)
                    context.on("request", lambda req: errors.append("unexpected request") if req.url not in allowed else None)
                    context.on("console", lambda msg: errors.append("console error") if msg.type == "error" else None)
                    context.on("weberror", lambda _: errors.append("browser error"))
                    context.on("page", lambda p: p.on("websocket", lambda _: errors.append("unexpected socket")))
                    exercise(context.new_page(), work / board.name, data, label, scheme,
                             screens / f"{label}.png" if screens else None)
                assert not errors, (label, errors)
            browser.close()
    return dict(ok=True, release=data["release"], production_approved=False, board_sha256=pin, chrome=version,
                profiles=PROFILES, rows=len(data["rows"]), reviewed_files=len(hashes), offline=True,
                unexpected_requests=0, console_errors=0, filtered_json=True, filtered_print=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("board", type=Path)
    parser.add_argument("--sha256", required=True, type=str.lower)
    parser.add_argument("--screens", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.board, args.sha256, args.screens), ensure_ascii=False))
