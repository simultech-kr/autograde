"""Exercise the mixed-release SQLite report offline with synthetic, disposable orders."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_ledger_report import _responsive
from playwright.sync_api import expect, sync_playwright
from scripts.deadlines_school.registry import store as previous
from scripts.service_school.registry import store, RELEASES
from scripts.school_ledger import store as original
from scripts.qa_files import _cli_path


def number(n):
    return f"ORD-DEMO{n:08d}"


def sample(work):
    db = work / "sample.db"
    original.init(db)
    key = "SHA256:" + "A" * 43

    def add(engine, n, state, replaces=None, client=None):
        who = dict(institution=f"ORG-DEMO{(client or n):08d}", order_id=number(n), actor="OP-DEMO")
        digest = sha256(who["order_id"].encode()).hexdigest()
        engine.register(db, bind=lambda: digest, **who, target=("ubuntu-amd64", "macos-arm64", "ubuntu-arm64")[n % 3],
                        edition="google" if not n % 2 else "standard", fingerprint=key,
                        replaces=number(replaces) if replaces else None)
        if state == "active":
            engine.transition(db, event="activate", **who, verify=lambda _: digest)
        elif state == "cancelled":
            engine.transition(db, event="cancel", reason="changed", **who)

    add(original, 1, "active")
    add(original, 2, "active")
    add(original, 3, "draft")
    add(previous, 4, "active", replaces=1, client=1)
    add(previous, 5, "active")
    add(previous, 6, "draft")
    add(store, 7, "active", replaces=4, client=1)
    add(store, 8, "cancelled")
    add(store, 9, "draft", replaces=5, client=5)
    for n in range(10, 27):
        add(store, n, "active")
    summary = store.listing(db)
    target = work / "report.html"
    result = json.loads(subprocess.check_output([sys.executable, "-ISB", ROOT / "scripts/service_ledger.py",
                                                 "report", "--db", db, "--output", target], cwd=work, timeout=20))
    assert result["ok"] and result["records"] == len(summary) == 26 and key not in target.read_text()
    assert result["sha256"] == sha256(target.read_bytes()).hexdigest()
    assert store.listing(db) == summary
    return target


def exercise(page, image):
    rows = page.locator("#results button")
    choice = page.get_by_role("combobox", name="서버 버전")
    query = page.locator("#query")
    filters = page.locator("#filters button")
    reset = page.locator("#reset")

    def counts(*expected):
        assert filters.locator("strong").all_inner_texts() == list(map(str, expected))
        assert sum(expected[1:]) == expected[0]

    def open_detail(n, hint):
        rows.filter(has_text=number(n)).press("Enter")
        expect(page.locator("#close")).to_be_focused()
        expect(page.locator("#identity")).to_contain_text(number(n))
        expect(page.locator("#advice")).to_contain_text(hint)

    counts(26, 3, 20, 2, 1)
    expect(rows).to_have_count(20)
    page.locator("#next").press("Enter")
    expect(rows).to_have_count(6)
    expect(rows.first).to_be_focused()
    for generation, hints in enumerate(((2, 3), (5, 6))):
        choice.select_option(RELEASES[generation])
        counts(3, 1, 1, 1, 0)
        expect(rows).to_have_count(3)
        expect(page.locator("#pager")).to_be_hidden()
        active, draft = hints
        open_detail(active, "교체 초안" if generation else "새 번호로 교체")
        if generation:
            page.locator("#chain button").press("Enter")
            expect(page.locator("#identity")).to_contain_text(number(9))
            expect(page.locator("#advice")).to_contain_text("전달할 수 없습니다")
        page.keyboard.press("Escape")
        open_detail(draft, "취소하고 새 번호")
        page.keyboard.press("Escape")
    choice.select_option(RELEASES[2])
    counts(20, 1, 18, 0, 1)
    for state, count in (("draft", 1), ("cancelled", 1), ("replaced", 0), ("active", 18)):
        page.locator(f'#filters button[data-key="{state}"]').press("Space")
        expect(rows).to_have_count(count)
        expect(page.locator("#count")).to_contain_text(f"{count}건")
    query.fill("org-demo00000001")
    counts(1, 0, 1, 0, 0)
    expect(rows).to_have_count(1)
    open_detail(7, "유효했습니다")
    for n, version in ((4, RELEASES[1]), (1, RELEASES[0])):
        page.locator("#chain button").filter(has_text="이전 번호").press("Enter")
        expect(page.locator("#facts")).to_contain_text(version)
        expect(page.locator("#identity b")).to_have_text(number(n))
        expect(page.locator("#advice")).to_contain_text("전달하지 마세요")
    page.locator("#chain button").filter(has_text="새 번호").press("Enter")
    expect(page.locator("#identity b")).to_have_text(number(4))
    layouts = _responsive(page)
    page.keyboard.press("Escape")
    expect(rows.first).to_be_focused()
    expect(query).to_have_value("org-demo00000001")
    expect(choice).to_have_value(RELEASES[2])
    reset.press("Enter")
    expect(query).to_have_value("")
    expect(choice).to_have_value("")
    expect(query).to_be_focused()
    query.fill(RELEASES[1].upper())
    counts(3, 1, 1, 1, 0)
    query.fill("아무 결과 없음")
    counts(0, 0, 0, 0, 0)
    expect(page.locator("#empty")).to_be_visible()
    query.fill("ORG-DEMO00000001")
    counts(3, 0, 1, 2, 0)
    expect(rows).to_have_count(3)
    layouts += _responsive(page)
    assert page.evaluate("document.getElementById('release').getBoundingClientRect().height >= 44")
    if image:
        page.set_viewport_size(dict(width=1180, height=760))
        page.emulate_media(color_scheme="light")
        query.blur()
        page.evaluate("window.scrollTo(0,0)")
        with image.open("xb") as out:
            out.write(page.screenshot(full_page=True, animations="disabled"))
    return layouts


def check(work, image):
    path = sample(work)
    events = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        with browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                 locale="ko-KR", reduced_motion="reduce") as context:
            context.set_default_timeout(5000)
            context.on("request", lambda r: events.append("request") if r.url != path.as_uri() else None)
            context.on("weberror", lambda _: events.append("error"))
            context.on("console", lambda m: events.append("console") if m.type == "error" else None)
            page = context.new_page()
            page.on("websocket", lambda _: events.append("socket"))
            page.on("download", lambda _: events.append("download"))
            page.goto(path.as_uri())
            layouts = exercise(page, image)
            assert layouts == 16 and not context.cookies() and not events and len(context.pages) == 1
            assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                !(await indexedDB.databases()).length && !(await caches.keys()).length""")
    return dict(passed=True, releases=RELEASES, layouts=layouts, chrome=version, combined_filters=True,
                scoped_counts=True, pagination=True, linked_versions=3, old_draft_advice=True, client_storage_empty=True,
                external_requests=0, screenshot_sha256=sha256(image.read_bytes()).hexdigest() if image else None,
                synthetic_orders=26, institution_orders=0, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--screenshot", type=_cli_path)
    options = cli.parse_args()
    if not (__debug__ and os.getuid() == os.geteuid() != 0 and sys.flags.isolated and sys.dont_write_bytecode):
        cli.error("Use Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    with TemporaryDirectory(prefix="ag-school-report-") as folder:
        summary = check(Path(folder).resolve(strict=True), options.screenshot)
    assert not os.path.lexists(folder)
    print(json.dumps(dict(summary, temporary_removed=True), sort_keys=True, indent=2))
