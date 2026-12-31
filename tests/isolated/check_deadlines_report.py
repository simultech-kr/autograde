"""Exercise the new supplier ledger report via the public CLI on two synthetic releases."""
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
from check_ledger_report import _responsive, check
from playwright.sync_api import expect, sync_playwright
from scripts.deadlines_school import registry
from scripts.qa_files import _cli_path
from scripts.school_ledger import store as old


def sample(work):
    db = work / "operations.db"
    old.init(db)
    key = "SHA256:" + "A" * 43

    def add(n, state, source, replaces=None):
        who = dict(institution=f"ORG-DEMO{(n if n != 3 else 1):08d}", order_id=f"ORD-DEMO{n:08d}", actor="OP-DEMO")
        digest = sha256(who["order_id"].encode()).hexdigest()
        source.register(db, bind=lambda: digest, **who, target=("ubuntu-amd64", "macos-arm64", "ubuntu-arm64")[n % 3],
                        edition="google" if not n % 2 else "standard", fingerprint=key, replaces=replaces)
        if state == "active":
            source.transition(db, event="activate", **who, verify=lambda _: digest)
        elif state == "cancelled":
            source.transition(db, event="cancel", reason="changed", **who)
        return who["order_id"]

    registered = add(1, "active", old)
    add(2, "active", old)
    add(3, "active", registry.store, registered)
    add(4, "cancelled", registry.store)
    add(5, "draft", registry.store)
    add(6, "active", registry.store)
    output = work / "report.html"
    result = json.loads(subprocess.check_output([sys.executable, "-ISB", ROOT / "scripts/deadlines_ledger.py", "report",
                                                 "--db", db, "--output", output]))
    assert result["ok"] and result["records"] == 6 and key not in output.read_text()
    assert result["sha256"] == sha256(output.read_bytes()).hexdigest()
    return output


def check_drafts(page, root):
    db = root / "drafts.db"
    old.init(db)
    org, actor = "ORG-TEST00000100", "OP-DEMO"
    for n, prior in ((1, None), (2, None), (3, 1), (4, None), (5, 4)):
        action = old if n < 5 else registry.store
        who = dict(institution=org, actor=actor, order_id=f"ORD-DEMO{n:08d}")
        digest = sha256(who["order_id"].encode()).hexdigest()
        action.register(db, **who, edition="standard", target="macos-arm64", fingerprint="SHA256:" + "A"*43,
                        bind=lambda: digest, replaces=f"ORD-DEMO{prior:08d}" if prior else None)
        if n in (1, 4):
            action.transition(db, event="activate", **who, verify=lambda _: digest)
    registry.store.transition(db, institution=org, actor=actor, order_id="ORD-DEMO00000004",
                              event="cancel", reason="withdrawn")
    target = root / "drafts.html"
    registry.operate("report", db=db, output=target)
    page.goto(target.as_uri())
    for n, advice in ((1, "교체 초안이 있습니다"), (2, "취소하고 새 번호로 신규"),
                      (3, "이전 유효 번호"), (5, "기존 번호가 유효하지 않습니다")):
        page.locator("#results button").filter(has_text=f"ORD-DEMO{n:08d}").click()
        expect(page.locator("#advice")).to_contain_text(advice)
        if n == 1:
            page.locator("#chain button").click()
            expect(page.locator("#identity")).to_contain_text("ORD-DEMO00000003")
        page.keyboard.press("Escape")


def review(path, image):
    info = check(path)
    events = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                      viewport={"width": 1240, "height": 880}, color_scheme="light", locale="ko-KR")
        context.set_default_timeout(5000)
        context.on("request", lambda r: events.append(r.url) if r.url not in (path.as_uri(), (path.parent / "drafts.html").as_uri()) else None)
        context.on("weberror", lambda _: events.append("error"))
        page = context.new_page()
        page.goto(path.as_uri())
        rows = page.locator("#results button")
        control = page.get_by_role("combobox", name="서버 버전")
        expect(rows).to_have_count(6)
        if image:
            with image.open("xb") as out:
                out.write(page.screenshot(full_page=True, animations="disabled"))
        control.select_option(label="직전 판")
        expect(rows).to_have_count(2)
        assert all("직전 판" in row for row in rows.all_inner_texts())
        page.locator('#filters [data-key="active"]').press("Space")
        expect(rows).to_have_count(1)
        rows.first.click()
        expect(page.locator("#advice")).to_contain_text("새 번호로 교체")
        page.keyboard.press("Escape")
        control.select_option(label="학생별 마감판")
        expect(rows).to_have_count(2)
        query = page.locator("#query")
        query.fill("ord-demo00000003")
        expect(rows).to_have_count(1)
        rows.first.press("Enter")
        expect(page.locator("#facts")).to_contain_text(registry.distribution.VERSION)
        page.locator("#chain button").press("Enter")
        expect(page.locator("#facts")).to_contain_text(registry.distribution.PREVIOUS)
        page.keyboard.press("Escape")
        expect(control).to_have_value(registry.distribution.VERSION)
        expect(query).to_have_value("ord-demo00000003")
        page.locator("#reset").click()
        expect(control).to_have_value("")
        expect(rows).to_have_count(6)
        control.select_option(label="직전 판")
        layouts = _responsive(page)
        check_drafts(page, path.parent)
        assert not events and not context.cookies()
    return dict(info, layouts=info["layouts"] + layouts, linked_versions=True, combined_filters=True, draft_paths=4,
                screenshot_sha256=sha256(image.read_bytes()).hexdigest() if image else None)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--screenshot", type=_cli_path)
    params = parser.parse_args()
    os.umask(0o077)
    with TemporaryDirectory(prefix="ag-school-filter-") as tmp:
        trial = review(sample(Path(tmp).resolve()), params.screenshot)
    assert not os.path.lexists(tmp)
    print(json.dumps(dict(trial, synthetic=True, temporary_removed=True), sort_keys=True, indent=2))
