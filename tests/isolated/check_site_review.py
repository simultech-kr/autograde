"""Test field review revision 2 locally, with the recorded Mac CLI outputs and no live installation."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_connection_guide import EDITION, THEMES, WIDTHS
from check_gradebook_site_guide import compact, inspect
from scripts import build_site_review as kit
from scripts.qa_files import _cli_path, _read

SAVED = ROOT / "docs/testing/assets/grade180"


def report(case, edition):
    return json.loads(_read(SAVED / f"{case}-{edition}.json", 32 << 10))


def choose(page, value):
    page.locator(f'input[value="{value}"]').check()


def locked(page):
    expect(page.locator("#tasks input:enabled")).to_have_count(0)
    expect(page.locator("#tasks input:checked")).to_have_count(0)
    expect(page.locator("#beginWindow")).to_be_disabled()
    expect(page.locator("#saveReview")).to_be_disabled()
    expect(page.locator("#remaining")).to_have_text("접속 확인 대기")
    expect(page.locator("#verdict")).not_to_contain_text("모두 확인했습니다")


def ready(page):
    group = page.locator("#readinessPair input")
    expect(group.nth(1)).to_be_disabled()
    page.locator("#beginWindow").press("Enter")
    expect(group.nth(1)).to_be_disabled()
    group.first.press("Space")
    group.nth(1).press("Space")
    expect(page.locator("#remaining")).to_have_text("현장 확인 완료")


def exercise(page, edition, temp):
    page.reload()
    choose(page, edition)
    data, change = report("site", edition), report("change", edition)
    live = data["report_live"]
    assert live == change["report_recovered"]
    total = 10 if edition == "google" else 9
    locked(page)
    inspect(page, dict(live, routes="not_checked", internal=None, https=None))
    locked(page)
    choose(page, "live")
    inspect(page, change["report_previous"])
    locked(page)
    inspect(page, live)
    assert page.locator("#tasks label b").all_text_contents()[-2:] == ["관리자 준비 상태 점검", "담당 교수자 확인"]
    boxes = page.locator("#tasks input")
    expect(boxes).to_have_count(total)
    for el in boxes.all()[:-2]:
        el.check()
    expect(page.locator("#remaining")).to_have_text("남은 항목 2건")
    ready(page)
    with page.expect_download() as event:
        page.locator("#saveReview").click()
    path = temp / (edition + ".json")
    event.value.save_as(path)
    event.value.delete()
    raw = _read(path, 4096)
    row = json.loads(raw)
    assert list(row) == ["schema", "version", "edition", "saved", "selected"]
    assert row["edition"] == edition and row["version"] == kit.VERSION
    assert row["selected"] == page.locator("#tasks label b").all_text_contents()

    group = page.locator("#readinessPair input")
    group.first.uncheck()
    expect(group.last).not_to_be_checked()
    ready(page)
    # A backgrounded tab may wake only for printing. Check time at print,
    # independently of the periodic callback, including a backward wall clock.
    for seconds in (301, -600):
        page.evaluate("n => { const now = Date.now(); Date.now = () => now + n * 1000; "
                      "window.dispatchEvent(new Event('beforeprint')); }", seconds)
        expect(page.locator("#windowText")).to_contain_text("만료")
        expect(page.locator("#tasks input:checked")).to_have_count(total - 2)
        expect(page.locator("#verdict")).not_to_contain_text("모두 확인했습니다")
        page.emulate_media(media="print")
        for selector in ("#command", "#reference", "#input", "#loadReview"):
            expect(page.locator(selector)).to_be_hidden()
        expect(page.locator("#verdict")).to_be_visible()
        page.emulate_media(media="screen")
        ready(page)
    choose(page, "local")
    page.locator("#cancel").click()
    expect(page.locator('[value="live"]')).to_be_checked()
    expect(page.locator("#remaining")).to_have_text("현장 확인 완료")
    page.locator("#input").fill(compact(change["report_partial"]))
    locked(page)
    page.locator("#inspect").click()
    locked(page)
    expect(page.locator("#problems")).to_contain_text("/v1/")
    inspect(page, live)
    expect(page.locator("#tasks input:checked")).to_have_count(0)
    boxes.first.check()
    inspect(page, live)
    expect(page.locator("#tasks input:checked")).to_have_count(0)
    boxes.first.check()
    choose(page, "local")
    page.locator("#agree").click()
    locked(page)
    choose(page, "live")
    inspect(page, live)
    boxes.first.check()
    inspect(page, data["report_stopped"])
    locked(page)
    other = "standard" if edition == "google" else "google"
    invalid = (dict(live, edition=other), dict(live, release="abc69d6ee0b9"), dict(live, production_approved=True),
               dict(live, ok=1), dict(live, internal=["web"]), dict(live, extra="text"),
               compact(live).replace("{", '{"ok":false,', 1), "not-a-field")
    for item in invalid:
        inspect(page, live)
        boxes.first.check()
        inspect(page, item, rejected=True)
        locked(page)

    page.reload()
    choose(page, edition)
    source = page.locator("#fileReview")
    source.set_input_files(path)
    expect(page.locator("#reference")).to_be_visible()
    expect(page.locator("#priorItems li")).to_have_count(total)
    locked(page)
    page.emulate_media(media="print")
    expect(page.locator("#reference")).to_be_hidden()
    page.emulate_media(media="screen")
    choose(page, "live")
    inspect(page, live)
    expect(page.locator("#tasks input:checked")).to_have_count(0)
    expect(page.locator("#reference")).to_be_visible()
    boxes.first.check()
    wrong = [dict(row, edition=other), dict(row, version="abc69d6ee0b9"), dict(row, schema="other"),
             dict(row, selected=row["selected"][-1:]), dict(row, selected=["not-a-field"]),
             dict(row, saved=None), dict(row, approval=True)]
    bad = [json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode() for item in wrong]
    for body in [*bad, b"x" * 4097, b"null", b""]:
        source.set_input_files({"name": "import.json", "mimeType": "application/json", "buffer": body})
        expect(page.locator("#fileNotice")).to_contain_text("JSON만")
        expect(page.locator("#tasks input:checked")).to_have_count(1)
        expect(page.locator("#reference")).to_be_hidden()
    # A late file read must never undo an explicit reset.
    page.evaluate("""() => {
      const original = File.prototype.text;
      File.prototype.text = async function () {
        const content = await original.call(this);
        return new Promise(resolve => { window.completeRead = () => resolve(content); });
      };
    }""")
    source.set_input_files(path)
    page.wait_for_function("() => !!window.completeRead")
    page.locator("#reset").click()
    page.locator("#agree").click()
    locked(page)
    page.evaluate("() => window.completeRead()")
    expect(page.locator("#reference")).to_be_hidden()
    return [len(invalid), len(bad) + 3]


def check(media=None):
    with TemporaryDirectory(prefix="ag-site-") as directory, sync_playwright() as pw:
        temp = Path(directory).resolve()
        folder = (temp if media is None else media) / kit.FOLDER
        result = kit.build(folder, check=media is not None)
        uri = (folder / "START.html").as_uri()
        failures = []
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=True, locale="ko-KR")
            ctx.route("**/*", lambda r: r.continue_() if r.request.url == uri else r.abort())
            ctx.on("request", lambda r: failures.append(r.resource_type) if r.url != uri else None)
            page = ctx.new_page()
            page.set_default_timeout(4200)
            page.on("pageerror", lambda error: failures.append(str(error)[:100]))
            page.on("console", lambda msg: failures.append(msg.type) if msg.type == "error" else None)
            page.goto(uri)
            for edition in EDITION:
                assert exercise(page, edition, temp) == [8, 10]
            page.reload()
            for target in ("start", "result", "classroom", "finish"):
                page.locator(f'nav a[href="#{target}"]').press("Enter")
                expect(page.locator("#" + target)).to_be_in_viewport()
            commands = {}
            for width, theme, edition, scope in product(WIDTHS, THEMES, EDITION, ("local", "live")):
                page.set_viewport_size({"width": width, "height": 900})
                page.emulate_media(color_scheme=theme)
                choose(page, edition)
                choose(page, scope)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (width, edition)
                assert page.locator("nav a, .choices label, button:visible, #tasks label, summary:visible").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().height>=44 && el.scrollWidth<=el.clientWidth+1)")
                label = edition + "-" + scope
                command = page.locator("#command").text_content()
                assert command.count(kit.COMMAND + ' --root "$root" --expect ' + edition) == (2 if scope == "live" else 1)
                assert commands.setdefault(label, command) == command
            for command in commands.values():
                subprocess.run(["/bin/bash", "-n"], input=command, text=True, check=True, env={"PATH": "/usr/bin:/bin"})
            assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
            assert not failures, failures
            version = browser.version
            ctx.close()
        assert kit.build(folder, check=True) == result
    assert not temp.exists()
    return dict(result, passed=True, chrome=version, live_installations=0, external_requests=0, layouts=64,
                edition_reports_rejected=8, edition_notes_rejected=10, tested_editions=list(EDITION),
                recorded_mac_reports=True, temporary_removed=True, timer_expiry=True, notes_read_only=True,
                commands={key: sha256(text.encode()).hexdigest() for key, text in commands.items()})


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    print(json.dumps(check(**vars(cli.parse_args())), indent=2, sort_keys=True))
