"""Replay the five Ubuntu field outcomes per edition in the shipped offline desk."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(HERE.parents[1])]
import check_history_ubuntu as host
from check_site_review import choose, inspect, locked
from scripts import build_history_desk as desk
from scripts.qa_files import _cli_path, _read


def exercise(page, uri, edition, rows, commands):
    page.goto(uri + "#" + edition)
    expect(page.locator("input[name=edition]:checked")).to_have_value(edition)
    expect(page.locator("input[name=edition]:disabled")).to_have_count(2)
    assert page.locator("#command").text_content() == commands[edition + "-local"]
    locked(page)

    # The command for the other edition emitted this refusal. It must not be
    # attributed to this edition, even when the installation itself was valid.
    inspect(page, rows["wrong_edition"], rejected=True)
    expect(page.locator("#error")).to_contain_text("다른 설치판")
    locked(page)
    inspect(page, rows["after_recovery"])
    expect(page.locator("#status")).to_contain_text("서버 버전 확인")
    expect(page.locator("#fileStatus")).to_have_text("확인 필요")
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
    total = 13 if edition == "google" else 12
    for key in ("upgraded", "fresh"):
        inspect(page, rows[key])
        expect(page.locator("#fileStatus")).to_have_text("일치")
        for side in ("internal", "https"):
            expect(page.locator("#" + side + "Status")).to_have_text("8건 통과")
        expect(page.locator("#problems")).to_be_empty()
        expect(page.locator("#tasks input:checked")).to_have_count(0)
        expect(page.locator("#remaining")).to_have_text(f"남은 항목 {total}건")
        expect(page.locator("#beginWindow")).to_be_enabled()
        page.locator("#tasks input").first.check()
    # Only this route failure is simulated. The guest verified both live paths.
    inspect(page, dict(rows["fresh"], ok=False, routes="failed", https=["api_route"]))
    expect(page.locator("#internalStatus")).to_have_text("8건 통과")
    expect(page.locator("#httpsStatus")).to_have_text("1건 실패")
    expect(page.locator("#problems")).to_contain_text("/v1/")
    expect(page.locator("#advice")).to_contain_text("Nginx")
    locked(page)

    # Use a real refusal with the matching selection to check the operator's
    # corrective action. Switching editions must clear the previous result.
    page.goto(uri + "#" + rows["wrong_edition"]["edition"])
    expect(page.locator("input[name=edition]:checked")).to_have_value(rows["wrong_edition"]["edition"])
    expect(page.locator("#fileStatus")).to_have_text("확인 전")
    locked(page)
    inspect(page, rows["wrong_edition"])
    expect(page.locator("#status")).to_have_text("설치판 확인")
    expect(page.locator("#advice")).to_contain_text("처음 설치한 판")
    locked(page)
    return total


def check(media, output):
    pair = host.arm64().verify(media, output)
    assert pair["release"] == desk.VERSION and pair["disks_removed"] and not pair["production_approved"]
    records = {}
    for edition in host.inputs.EDITIONS:
        raw = _read(output / edition / "summary.json", 96 << 10)
        assert sha256(raw).hexdigest() == pair["receipts"][edition]
        records[edition] = json.loads(raw)["receipt"]["guest_result"]["field_checks"]
    folder = media / desk.FOLDER
    kit = desk.desk.build(media, folder, check=True)
    uri = (folder / "site/START.html").as_uri() + "?platform=ubuntu"
    commands = host.inputs._commands()
    errors = []
    with TemporaryDirectory(prefix="ag-ubuntu-guide-") as temp, sync_playwright() as pw:
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=temp) as browser:
            ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=False, locale="ko-KR")
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.partition("#")[0] == uri else r.abort())
            ctx.on("request", lambda r: errors.append("request") if r.url.partition("#")[0] != uri else None)
            page = ctx.new_page()
            page.set_default_timeout(4500)
            page.on("pageerror", lambda _: errors.append("script"))
            page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
            tasks = {ed: exercise(page, uri, ed, rows, commands) for ed, rows in records.items()}
            assert page.evaluate("!localStorage.length && !sessionStorage.length")
            version = browser.version
            ctx.close()
            assert not errors, errors
    assert not os.path.lexists(temp) and desk.desk.build(media, folder, check=True) == kit
    return dict(passed=True, production_approved=False, chrome=version, release=desk.VERSION,
                architecture=pair["architecture"], receipts=pair["receipts"], desk_sha256=kit["zip_sha256"],
                tasks=tasks, replayed={ed: sorted(rows) for ed, rows in records.items()},
                wrong_edition_rejected=True, prior_release_blocked=True, files_only_locked=True,
                synthetic_https_failure="api_route", commands_matched=True, external_requests=0,
                installations=0, temporary_removed=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(**vars(cli.parse_args())), sort_keys=True, indent=2))
