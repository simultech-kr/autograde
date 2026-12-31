"""Offline checks for both evidence and redacted response screens (synthetic keys only)."""
import argparse
from codecs import BOM_UTF8
import csv
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_portal_sources as sources

WIDTHS = (320, 375, 455, 456, 460, 461, 620, 621, 760, 761, 768, 900, 901, 1101, 1440)


def sample(kit, root, number=53):
    """Build an isolated review with no customer information or real respondent."""
    def ssh(*args):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=root, timeout=10, check=True,
                              capture_output=True, env={"HOME": str(root), "LC_ALL": "C"}).stdout
    ssh("-q", "-t", "ed25519", "-N", "", "-f", "sample", "-C", "sample@example.invalid")
    key = root / "sample.pub"
    pin = ssh("-lf", key).split()[1].decode()
    batch = root / "internal"
    batch.mkdir()
    (batch / "text.txt").write_text("NOT A REAL REPLY. Test only.", encoding="utf-8")
    items = [("component-0093", "reviewed", "text.txt"), ("component-0043", "needs-info", "text.txt")]
    if number >= 54:
        items.append(("component-0261", "received", "text.txt"))
    sources.responses.prepare(kit / "index.json", sources.index_pin(number), batch, pin, items)
    ssh("-Y", "sign", "-f", "sample", "-n", sources.responses.NAMESPACE, batch / "responses.json")
    result = root / "result"
    sources.report(kit, result, [(batch, key, pin)], number=number)
    return result


def layout(page):
    issues = page.evaluate("""() => {
        const problems=[];
        const all=[document.documentElement, ...document.querySelectorAll(
          'nav, nav a, .line, .line>span, .badge, .tools, .export-bar, .export-bar>*, dialog[open], dialog[open] *')];
        const save=document.querySelector('#save-list');
        if(save){
          const r=save.getBoundingClientRect(), bar=save.parentElement.getBoundingClientRect();
          if(r.height<44 || Math.abs(bar.right-r.right)>1 || (window.innerWidth<=460 && Math.abs(bar.left-r.left)>1))
            problems.push('export button');
          for(const other of save.parentElement.querySelectorAll('#count,#batch')){
            const p=other.getBoundingClientRect();
            if(p.right>r.left && p.bottom>r.top && p.top<r.bottom)problems.push('export overlap');
          }
        }
        for(const el of all) if(el.clientWidth && el.scrollWidth>el.clientWidth+1)
          problems.push([el.className||el.tagName,el.scrollWidth-el.clientWidth]);
        const lines=[...document.querySelectorAll('.head,button.line')].filter(el=>el.offsetWidth);
        if(window.innerWidth>900 && lines.length){
          const pos=el=>Array.from(el.children).slice(0,4).map(cell=>cell.getBoundingClientRect().x);
          const target=pos(lines[0]);
          if(lines.some(el=>pos(el).some((x,i)=>Math.abs(x-target[i])>1)))problems.push('columns');
          const controls=[...document.querySelectorAll('.tools input,.tools select,.tools button')];
          const bottoms=controls.map(el=>el.getBoundingClientRect().bottom);
          if(Math.max(...bottoms)-Math.min(...bottoms)>1)problems.push('toolbar');
        }
        return problems.slice(0,3);
    }""")
    assert not issues, (page.viewport_size, page.url.split("#")[-1][-20:], issues)


def visit(page, mode):
    selector = 'nav a[href="#' + mode + '"]'
    page.locator(selector).click()
    page.locator(selector + '[aria-current]').wait_for()
    assert page.locator("nav a[aria-current]").count() == 1


def links(root, values):
    for url in values:
        parsed = urlsplit(url)
        assert parsed.scheme == "file" and not (parsed.netloc or parsed.query or parsed.fragment)
        local = Path(unquote(parsed.path))
        assert local.resolve(strict=True).is_relative_to(root) and local.is_file() and not local.is_symlink()


def download(page, mode, ids, sensitive, status, number=54):
    """Use the visible export button. Never save the private CSV in the evidence set."""
    save = page.locator("#save-list:enabled")
    save.wait_for(state="visible")
    assert save.is_visible() and save.is_enabled()
    with page.expect_download() as event:
        save.click()
    item = event.value
    assert item.suggested_filename == f"Autograde-R10.49.{number}-{mode}.csv"
    try:
        raw = item.path().read_bytes()
    finally:
        item.delete()
    assert raw.startswith(BOM_UTF8)
    text = raw.decode("utf-8-sig")
    assert not any(value in text for value in sensitive), "private value in CSV"
    header, *records = csv.reader(StringIO(text, newline=""), strict=True)
    assert header[0] == "판" and len(header) == len(set(header)) and all(header)
    assert ("항목 ID" in header) == (mode == "cases")
    assert all(len(row) == len(header) and row[0] == f"R10.49.{number}" for row in records)
    # Real scoped npm names begin with '@'. A spreadsheet must see plain text.
    for row in [header, *records]:
        for value in row:
            assert not value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")), "formula-like CSV cell"
            assert not value.startswith(("\t", "\n", "\r")), "control character in CSV"
    column = header.index({"cases": "항목 ID", "packages": "SHA-256", "profiles": "원본 ZIP"}[mode])
    assert [row[column] for row in records] == ids, (mode, len(records), len(ids))
    if mode == "cases":
        status_col = header.index("검토 상태")
        expected = {"component-0093": "검토 기록 있음", "component-0043": "추가 확인",
                    "component-0261": "자료 접수"}
        for identity, row in zip(ids, records, strict=True):
            assert row[status_col] == (expected.get(identity, "자료 미접수") if status else "미적용")
    return len(records)


def account_changes(page, root, data, number=55):
    """Compare the operator's displayed changes against the two adjacent wheel releases."""
    row, = [case for case in data["cases"] if "first_party" in case]
    assert row["id"] == "component-0261" and data["release"] == f"R10.49.{number}"
    own = row["first_party"]
    assert own["proof"] == "first-party/changes.json" and own["previous"] == f"R10.49.{number-1}"
    if number == 55:
        assert own["added"] == ["autograde/instructor_account_history.py"]
        assert own["changed"] == [
            "autograde/instructor_account_web.py", "autograde/instructor_navigation.py",
            "autograde/instructor_sessions.py", "autograde/operations_portal.py", "autograde/platform_http.py",
        ]
        assert own["unchanged"] == 274
    elif number == 61:
        assert own["added"] == ["autograde/backup_checkpoints.py", "autograde/backup_extensions.py",
                                "autograde/backup_ide_health.py", "autograde/instructor_course_opening.py"]
        assert len(own["changed"]) == 22 and own["unchanged"] == 264
        assert "autograde/learning_checkpoints.py" in own["changed"]
    else:
        assert number == 56 and not own["added"] and own["unchanged"] == 273
        assert own["changed"] == [
            "autograde/instructor_assignment_catalog.py", "autograde/instructor_course_start.py",
            "autograde/instructor_portal.py", "autograde/instructor_web.py",
            "autograde/student_membership_api.py", "autograde/student_registration.py",
            "autograde/student_registration_web.py",
        ]
    assert own["metadata"] == ["school_autograde-0.1.0.dist-info/RECORD"]
    proof = json.loads((root / own["proof"]).read_bytes())
    assert proof["release"] == data["release"] and proof["previous_release"] == own["previous"]
    assert proof["wheel_sha256"] == row["sha256"] and proof["previous_wheel_sha256"] == own["previous_sha256"]
    comparison = proof["comparison"]
    assert comparison["added_members"] == own["added"] and comparison["removed_members"] == []
    assert sorted(comparison["changed_payload_members"]) == own["changed"]
    assert sorted(comparison["changed_metadata_members"]) == own["metadata"]
    assert comparison["unchanged_members"] == own["unchanged"]
    text = page.inner_text("#body")
    assert own["previous"] in text and f"{own['unchanged']}개" in text
    for heading, paths in (("새로 포함한 파일", own["added"]),
                           ("내용을 변경한 파일", own["changed"] + own["metadata"])):
        if not own["added"] and paths:
            entries = page.locator('#body ul li code')
        else:
            entries = page.locator(f'#body h3:text-is("{heading}") + ul li code')
        assert entries.all_inner_texts() == paths
        assert all(entry.is_visible() for entry in entries.all())
    for path in own["added"] + own["changed"] + own["metadata"]:
        assert text.count(path) == 1, path
    return dict(added=own["added"], changed=own["changed"], metadata=own["metadata"],
                unchanged=own["unchanged"], matching_proof=True, visible=True)


def worklists(page, root, output, status, number=54):
    """Match selected scope, deployment, query, order and empty states to the downloaded worklists."""
    data = json.loads((root / "index.json").read_bytes())
    filenames = {row["key"]: row["file"] for row in data["profiles"]}
    sensitive = {"SHA256:", "sample@example.invalid", "NOT A REAL REPLY", "text.txt", str(root), "responses.json"}
    if status:
        report = json.loads((root / "status.json").read_bytes())
        sensitive.update(row[key] for row in report["cases"] if "inspector" in row
                         for key in ("inspector", "manifest_sha256", "document_sha256"))
    counts = {}
    extra = {}
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1440, "height": 900})
    captures = []
    for mode, total in (("cases", 43), ("packages", 96), ("profiles", 7)):
        visit(page, mode)
        page.click("#clear")
        choices = page.locator("#scope option").evaluate_all("els=>els.map(e=>e.value)")
        assert len(choices) == len(set(choices))
        assert ("own" in choices) == (mode == "cases")
        for key in ("received", "needs-info", "missing"):
            assert (key in choices) == (mode == "cases" and status)
        counts[mode] = {}

        def check(label, count, *, identity=None):
            ids = page.locator("button.line").evaluate_all("els=>els.map(el=>el.dataset.key)")
            assert len(ids) == count and len(ids) == len(set(ids)), (mode, label, count, len(ids))
            if identity:
                assert ids == [identity]
            if mode == "profiles":
                ids = [filenames[key] for key in ids]
            if not ids:
                assert page.locator("#save-list").is_disabled() and page.locator(".empty").is_visible()
                counts[mode][label] = 0
                return
            counts[mode][label] = download(page, mode, ids, sensitive, status, number)

        check("all", total)
        page.fill("#find", "nonexistent-entry!")
        check("empty", 0)
        page.click("#clear")
        if mode == "cases":
            teams = sorted({r["worklist"]["team"] for r in data["cases"]})
            for i, team in enumerate(teams):
                page.select_option("#scope", f"team-{i}")
                assert page.locator("button.line").evaluate_all("els=>els.map(el=>el.dataset.key)") == [
                    r["id"] for r in data["cases"] if r["worklist"]["team"] == team]
            page.select_option("#scope", "topic-missing")
            assert page.locator("button.line").count() == sum(r["topic"] == "missing" for r in data["cases"])
            page.select_option("#scope", "own")
            check("own", 1, identity="component-0261")
            page.locator("button.line").click()
            refs = page.locator("#body a").evaluate_all("els=>els.map(el=>el.href)")
            links(root, refs)
            assert (root / "first-party/changes.json").as_uri() in refs
            if number in (55, 56, 61):
                extra["account_changes"] = account_changes(page, root, data, number)
            layout(page)
            if not status:
                captures.append("first-party.png")
                page.screenshot(path=output / captures[-1])
            page.click("#close")
            if status:
                for key, n, identity in (("received", 1, "component-0261"), ("needs-info", 1, "component-0043"),
                                         ("missing", 40, None)):
                    page.select_option("#scope", key)
                    check(key, n, identity=identity)
                page.select_option("#scope", "received")
                page.locator("#save-list:enabled").wait_for(state="visible")
                captures.append("response-filter.png")
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=output / captures[-1])
            page.select_option("#scope", "extraProof")
            page.select_option("#profile", "standard/ubuntu-arm64")
            page.fill("#find", "client-only")
            check("scoped_search", 2)
        if mode == "packages":
            page.select_option("#profile", "standard/ubuntu-arm64")
            page.fill("#find", "@next/swc")
            check("scoped_search", 1)
        if mode == "profiles":
            page.select_option("#scope", "install")
            page.fill("#find", "ubuntu-amd64")
            check("scoped_search", 2)
            page.click("#clear")
            page.select_option("#scope", "update")
            check("update", 1, identity="update")
        page.click("#clear")
    return {"export_rows": counts, "downloads": sum(n > 0 for trials in counts.values() for n in trials.values()),
            "disabled_empty_lists": 3, "formula_like_cells": 0, "private_values_in_csv": 0,
            "utf8_bom": True, "first_party_link": True, "captures": captures, **extra}


def verify(page, root, output, status, number=53):
    page.goto((root / "START.html").as_uri())
    page.locator("button.line").first.wait_for()
    urls = set(page.locator("footer a").evaluate_all("els => els.map(el=>el.href)"))
    assert ("검토 필요 42건" if status else "회신 기록 미적용") in page.inner_text("#batch")
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 880 if width >= 900 else 780})
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            current = None
            for mode, count in (("cases", 43), ("packages", 96), ("profiles", 7)):
                visit(page, mode)
                assert page.locator("button.line").count() == count
                dims = page.locator("nav a").evaluate_all(
                    "els=>els.map(e=>{const r=e.getBoundingClientRect();return [r.left,r.top,r.width,r.height]})")
                assert current is None or current == dims, (width, mode, current, dims)
                current = dims
                layout(page)
                if not status and mode == "cases" and (width, theme) == (1440, "light"):
                    page.screenshot(path=output / "overview.png")
                button = page.locator("button.line").first
                button.focus()
                page.keyboard.press("Enter")
                assert page.locator("#detail").is_visible() and page.locator("#close").evaluate("e=>e===document.activeElement")
                layout(page)
                if not status and mode == "cases" and (width, theme) == (375, "dark"):
                    page.screenshot(path=output / "detail.png")
                page.keyboard.press("Escape")
                assert not page.locator("#detail").is_visible() and button.evaluate("e=>e===document.activeElement")
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                assert page.locator("nav").bounding_box()["y"] <= 1
                page.evaluate("window.scrollTo(0,0)")
    page.set_viewport_size({"width":320,"height":720})
    dialogs = 0
    for mode in ("cases", "packages", "profiles"):
        visit(page, mode)
        doors = page.locator("button.line").evaluate_all("""els => els.map(el=>{
            el.click();
            const dialog=document.querySelector('dialog[open]');
            const refs=[...dialog.querySelectorAll("a")].map(a=>a.href);
            const clean=!/undefined|\\[object Object\\]|\\bnull\\b/.test(dialog.innerText);
            const fits=dialog.scrollWidth<=dialog.clientWidth+1;
            document.querySelector('#close').click();
            return {refs,valid:clean&&fits,key:el.dataset.key};
        })""")
        for item in doors:
            assert item["valid"] and item["refs"], item["key"]
            if number >= 54 and mode == "cases":
                assert (root / "worklist" / (item["key"] + ".txt")).as_uri() in item["refs"]
            urls.update(item["refs"])
            dialogs += 1
    links(root, urls)
    visit(page, "cases")
    page.select_option("#scope", "extraProof")
    assert page.locator("button.line").count() == 10
    page.select_option("#profile", "standard/ubuntu-arm64")
    page.fill("#find", "client-only")
    assert page.locator("button.line").count() == 2
    visit(page, "packages")
    assert page.input_value("#profile") == "standard/ubuntu-arm64"
    assert page.locator("button.line").count() == 78
    page.fill("#find", "nonexistent-entry!")
    assert page.locator(".empty").is_visible()
    page.go_back()
    page.locator('nav a[href="#cases"][aria-current]').wait_for()
    assert page.input_value("#find") == "client-only" and page.input_value("#scope") == "extraProof"
    assert page.locator("button.line").count() == 2
    page.click("#clear")
    assert page.input_value("#profile") == "" and page.locator("button.line").count() == 43
    for scope, expected in (("pending", 42 if status else 43), ("done", 1 if status else 0)):
        page.select_option("#scope", scope)
        assert page.locator("button.line").count() == expected
    if status:
        page.locator("button.line").click()
        assert "담당자 지문" in page.inner_text("#body")
        assert "NOT A REAL REPLY" not in page.inner_text("#body")
        page.click("#close")
    visit(page, "profiles")
    page.locator('[data-key="update"]').click()
    page.click("#pick")
    assert page.input_value("#profile") == "update" and page.locator("button.line").count() == 8
    visit(page, "packages")
    assert "갱신 ZIP" in page.inner_text(".empty")
    page.click("#clear")
    for scope, expected in (("attested", 51), ("none", 45), ("historical-key", 11), ("file-index", 24)):
        page.select_option("#scope", scope)
        assert page.locator("button.line").count() == expected
    page.reload()
    assert page.input_value("#profile") == "" and page.input_value("#find") == ""
    assert page.locator("button.line").count() == 96
    result = {"dialogs": dialogs, "unique_local_links": len(urls), "checks_per_screen": 2*len(WIDTHS)}
    if number >= 54:
        result["worklists"] = worklists(page, root, output, status, number)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", type=int, choices=(53, 54, 55, 56, 61), default=53)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    kit, output = args.kit.resolve(strict=True), args.output.resolve()
    assert not output.is_relative_to(kit)
    output.mkdir(exist_ok=False)
    errors, external = [], []
    with TemporaryDirectory() as base, sync_playwright() as playwright:
        result = sample(kit, Path(base).resolve(), args.release)
        browser = playwright.chromium.launch(channel="chrome", chromium_sandbox=True)
        report = {"chrome": browser.version, "widths": WIDTHS, "themes": ["light", "dark"],
                  "release": f"R10.49.{args.release}", "production_approved": False, "synthetic_responses": True}
        for title, directory in (("original", kit), ("private_sample", result)):
            page = browser.new_page(offline=True, accept_downloads=True)
            page.set_default_timeout(3500)
            page.on("pageerror", lambda e: errors.append(type(e).__name__))
            page.on("console", lambda e: errors.append(e.type) if e.type == "error" else None)
            page.on("request", lambda r: external.append(1) if urlsplit(r.url).scheme not in ("file", "blob") else None)
            report[title] = verify(page, directory, output, title == "private_sample", args.release)
            page.close()
        browser.close()
    assert not errors and not external, (errors, external)
    report.update(errors=0, external_requests=0, menu_stable=True, filter_restored=True)
    text = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    (output / "report.json").write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    os.umask(0o077)
    main()
