"""Replay the seven Ubuntu field outcomes per edition and verify the classwork checklist."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(HERE.parents[1])]
import check_classwork_ubuntu as host
from check_site_review import THEMES, WIDTHS, choose, inspect, locked, ready
from scripts import build_classwork_site as site
from scripts.qa_files import _cli_path, _read


def layouts(page, uri, commands):
    page.goto(uri)
    for target in ("start", "result", "classroom", "finish"):
        page.locator(f'nav a[href="#{target}"]').press("Enter")
        expect(page.locator("#" + target)).to_be_in_viewport()
    count = 0
    for width, theme, edition, scope in product(WIDTHS, THEMES, host.inputs.EDITIONS, ("local", "live")):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme=theme)
        choose(page, edition)
        choose(page, scope)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator("nav a, .choices label, button:visible, #tasks label, summary:visible").evaluate_all(
            "els=>els.every(el=>el.getBoundingClientRect().height>=44 && el.scrollWidth<=el.clientWidth+1)")
        assert page.locator("#command").text_content() == commands[edition + "-" + scope]
        count += 1
    return count


def exercise(page, uri, edition, rows, commands, folder, screens):
    page.goto(uri)
    choose(page, edition)
    expect(page.locator("input[name=edition]:checked")).to_have_value(edition)
    expect(page.locator("input[name=edition]:enabled")).to_have_count(2)
    assert page.locator("#command").text_content() == commands[edition + "-local"]
    locked(page)

    # The command for the other edition emitted this refusal. It must not be
    # attributed to this edition, even when the installation itself was valid.
    inspect(page, rows["wrong_edition"], rejected=True)
    expect(page.locator("#error")).to_contain_text("다른 설치판")
    locked(page)
    inspect(page, rows["rolled_back"])
    expect(page.locator("#status")).to_contain_text("서버 버전 확인")
    locked(page)
    inspect(page, rows["after_recovery"])
    expect(page.locator("#status")).to_contain_text("서버 버전 확인")
    expect(page.locator("#fileStatus")).to_have_text("확인 필요")
    locked(page)
    inspect(page, rows["rollback_recovered"])
    expect(page.locator("#fileStatus")).to_have_text("일치")
    expect(page.locator("#httpsStatus")).to_have_text("미점검")
    locked(page)
    inspect(page, rows["stopped_files"])
    expect(page.locator("#fileStatus")).to_have_text("일치")
    for side in ("internal", "https"):
        expect(page.locator("#" + side + "Status")).to_have_text("미점검")
    expect(page.locator("#advice")).to_contain_text("파일과 접속")
    locked(page)

    choose(page, "live")
    assert page.locator("#command").text_content() == commands[edition + "-live"]
    inspect(page, rows["stopped_files"], rejected=True)
    expect(page.locator("#error")).to_contain_text("점검 범위가 다릅니다")
    locked(page)
    total = 21 if edition == "google" else 20
    for key in ("upgraded", "restored"):
        inspect(page, rows[key])
        expect(page.locator("#fileStatus")).to_have_text("일치")
        for side in ("internal", "https"):
            expect(page.locator("#" + side + "Status")).to_have_text("8건 통과")
        expect(page.locator("#problems")).to_be_empty()
        expect(page.locator("#tasks input:checked")).to_have_count(0)
        expect(page.locator("#remaining")).to_have_text(f"남은 항목 {total}건")
        expect(page.locator("#beginWindow")).to_be_enabled()
        labels = page.locator("#tasks label b").all_text_contents()
        assert len(labels) == total and all(labels.count(row[0]) == 1 for row in site.TASKS)
        expect(page.locator("body")).to_contain_text("SQLite 스키마 29를 유지합니다")
        expect(page.locator("#classroom")).to_contain_text("분반 마감 전에 두 학생 모두 제출")
        if key == "upgraded":
            page.locator("#classroom summary").press("Enter")
            expect(page.locator("#classroom details")).to_contain_text("재확인이 나오면 멈추세요")
            if screens and edition == "standard":
                for width, theme in ((390, "dark"), (1366, "light")):
                    page.set_viewport_size({"width": width, "height": 984})
                    page.emulate_media(color_scheme=theme)
                    page.locator('nav a[href="#classroom"]').click()
                    page.evaluate("document.getElementById('classroom').scrollIntoView({behavior:'instant'})")
                    page.screenshot(path=screens / (theme + ".png"))
            page.locator("#classroom summary").press("Enter")
        for task, _ in site.TASKS:
            page.locator("#tasks label").filter(has_text=task).locator("input").check()
        expect(page.locator("#remaining")).to_have_text(f"남은 항목 {total - len(site.TASKS)}건")
    # Saved check marks cannot authorize a class or outlive the review window.
    for box in page.locator("#tasks input").all()[:-2]:
        box.check()
    ready(page)
    with page.expect_download() as event:
        page.locator("#saveReview").click()
    saved = folder / (edition + ".json")
    event.value.save_as(saved)
    event.value.delete()
    row = json.loads(_read(saved, 4096))
    assert list(row) == ["schema", "version", "edition", "saved", "selected"]
    assert row["edition"] == edition and row["version"] == site.VERSION
    assert row["selected"] == page.locator("#tasks label b").all_text_contents()
    page.evaluate("""() => {
        const now = Date.now();
        Date.now = () => now + 301000;
        window.dispatchEvent(new Event("beforeprint"));
    }""")
    expect(page.locator("#windowText")).to_contain_text("만료")
    expect(page.locator("#tasks input:checked")).to_have_count(total - 2)
    page.emulate_media(media="print")
    for selector in ("#input", "#reference", "#command", "#loadReview"):
        expect(page.locator(selector)).to_be_hidden()
    expect(page.locator("#verdict")).to_be_visible()
    page.emulate_media(media="screen")
    # Only this route failure is simulated. The guest verified both live paths.
    inspect(page, dict(rows["restored"], ok=False, routes="failed", https=["api_route"]))
    expect(page.locator("#internalStatus")).to_have_text("8건 통과")
    expect(page.locator("#httpsStatus")).to_have_text("1건 실패")
    expect(page.locator("#problems")).to_contain_text("/v1/")
    expect(page.locator("#advice")).to_contain_text("Nginx")
    locked(page)

    # Use a real refusal with the matching selection to check the operator's
    # corrective action. Switching editions must clear the previous result.
    choose(page, rows["wrong_edition"]["edition"])
    page.locator("#agree").click()
    expect(page.locator("input[name=edition]:checked")).to_have_value(rows["wrong_edition"]["edition"])
    expect(page.locator("#fileStatus")).to_have_text("확인 전")
    locked(page)
    inspect(page, rows["wrong_edition"])
    expect(page.locator("#status")).to_have_text("설치판 확인")
    expect(page.locator("#advice")).to_contain_text("처음 설치한 판")
    locked(page)
    page.reload()
    choose(page, edition)
    page.locator("#fileReview").set_input_files(saved)
    expect(page.locator("#reference")).to_be_visible()
    expect(page.locator("#priorItems li")).to_have_count(total)
    locked(page)
    choose(page, "live")
    inspect(page, rows["restored"])
    expect(page.locator("#tasks input:checked")).to_have_count(0)
    expect(page.locator("#reference")).to_be_visible()
    obsolete = json.dumps(dict(row, version="3d1ca87cd4ba"), ensure_ascii=False).encode()
    page.locator("#fileReview").set_input_files(
        {"name": "earlier.json", "mimeType": "application/json", "buffer": obsolete})
    expect(page.locator("#fileNotice")).to_contain_text("JSON만")
    expect(page.locator("#tasks input:checked")).to_have_count(0)
    return total


def check(media, output, screens=None):
    pair = host.arm64().verify(media, output)
    assert pair["release"] == site.VERSION and pair["disks_removed"] and not pair["production_approved"]
    records = {}
    for edition in host.inputs.EDITIONS:
        raw = _read(output / edition / "summary.json", 96 << 10)
        assert sha256(raw).hexdigest() == pair["receipts"][edition]
        records[edition] = json.loads(raw)["receipt"]["guest_result"]["field_checks"]
    return replay(media, pair, records, screens)


def replay(media, pair, records, screens=None):
    if screens:
        screens.mkdir(mode=0o700)
    folder = media / site.FOLDER
    kit = site.build(folder, check=True)
    uri = (folder / "START.html").as_uri()
    commands = host.inputs._commands()
    errors = []
    with TemporaryDirectory(prefix="ag-ubuntu-guide-") as temp, sync_playwright() as pw:
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=temp) as browser:
            ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=True, locale="ko-KR")
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.partition("#")[0] == uri else r.abort())
            ctx.on("request", lambda r: errors.append("request") if r.url.partition("#")[0] != uri else None)
            page = ctx.new_page()
            page.set_default_timeout(4500)
            page.on("pageerror", lambda _: errors.append("script"))
            page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
            tasks = {ed: exercise(page, uri, ed, rows, commands, Path(temp).resolve(strict=True), screens) for ed, rows in records.items()}
            count = layouts(page, uri, commands)
            assert page.evaluate("!localStorage.length && !sessionStorage.length")
            version = browser.version
            ctx.close()
            assert not errors, errors
    assert not os.path.lexists(temp) and site.build(folder, check=True) == kit
    return dict(passed=True, production_approved=False, chrome=version, release=site.VERSION,
                architecture=pair["architecture"], receipts=pair["receipts"], site_sha256=kit["zip_sha256"],
                classwork_steps_checked=len(site.TASKS), tasks=tasks,
                saved_review_reopened=True, obsolete_review_blocked=True, replayed={ed: sorted(rows) for ed, rows in records.items()},
                wrong_edition_rejected=True, prior_release_blocked=True, files_only_locked=True,
                synthetic_https_failure="api_route", commands_matched=True, external_requests=0,
                installations=0, temporary_removed=True, layouts=count, timer_expiry=True,
                keyboard_navigation=True, print_layout=True,
                commands={key: sha256(text.encode()).hexdigest() for key, text in commands.items()})


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    cli.add_argument("--screens", type=_cli_path)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(**vars(cli.parse_args())), sort_keys=True, indent=2))
