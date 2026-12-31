"""Exercise the shipped guide offline, using captured route flags and synthetic failure cases."""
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
from check_site_review import choose, compact, inspect, locked, ready
from scripts import build_history_site as kit
from scripts.check_gradebook_site import _routes
from scripts.qa_files import _cli_path, _read

RECORDS = {
    "standard": "d8fc474896d4148584036376278b3faf5d47455c32e356c28c8834631b97d60d",
    "google": "d354ec1c604e678671d91965a4f03bbc5f974b2fa5f5e8d118cc3d461dee613b",
}


def replay(edition):
    raw = _read(ROOT / "docs/testing/assets/grade188" / (edition + ".json"), 64 << 10)
    assert sha256(raw).hexdigest() == RECORDS[edition]
    data = json.loads(raw)
    assert data["passed"] and data["support_fingerprint"] == kit.MANIFESTS[edition][:16]
    assert data["history_download"] and data["history_teacher_denied"] and data["report_progress"]["filters_checked"]
    result, = data["routes"]
    response = dict(ok=True, result=dict(result, production_ready=False))
    state, missing = _routes(compact(response).encode())
    assert state == "passed"
    return dict(missing, routes=state, edition=edition, installation="verified",
                release=kit.VERSION, production_approved=False, ok=True)


def exercise(page, edition, temp):
    page.reload()
    choose(page, edition)
    other = "standard" if edition == "google" else "google"
    live = replay(edition)
    local = dict(live, routes="not_checked", internal=None, https=None)
    previous = dict(live, release=kit.review.VERSION)
    count = 12 if edition == "standard" else 13
    locked(page)
    inspect(page, local)
    locked(page)
    choose(page, "live")
    inspect(page, previous, rejected=True)
    locked(page)
    inspect(page, dict(local, installation="release", ok=False))
    expect(page.locator("#status")).to_contain_text("서버 버전 확인")
    locked(page)
    inspect(page, live)
    labels = page.locator("#tasks label b").all_text_contents()
    assert len(set(labels)) == len(labels) == count
    assert labels[-2:] == ["관리자 준비 상태 점검", "담당 교수자 확인"]
    assert labels[-9:-4] == ["보고서만 저장", "과제 수령과 채점", "코드만 제출", "재제출과 보고서", "관리자 점검 이력"]
    checks = page.locator("#tasks label")
    expect(checks.nth(-9)).to_contain_text("코드 미제출")
    expect(checks.nth(-7)).to_contain_text("보고서 미저장과 코드 접수")
    expect(checks.nth(-5)).to_contain_text("TXT")
    expect(checks.nth(-1)).to_contain_text("점검 이력에 접근할 수 없습니다")
    assert ("Google 연동 설정" in labels) == (edition == "google")

    boxes = page.locator("#tasks input")
    for box in boxes.all()[:-2]:
        box.check()
    ready(page)
    for i in (-9, -7, -5):
        boxes.nth(i).uncheck()
        expect(page.locator("#remaining")).to_have_text("남은 항목 1건")
        boxes.nth(i).check()
    with page.expect_download() as event:
        page.locator("#saveReview").click()
    path = temp / (edition + ".json")
    event.value.save_as(path)
    event.value.delete()
    row = json.loads(_read(path, 4096))
    assert list(row) == ["schema", "version", "edition", "saved", "selected"]
    assert row["edition"] == edition and row["version"] == kit.VERSION and row["selected"] == labels
    for seconds in (301, -600):
        page.evaluate("""n => {
          const prior = Date.now;
          Date.now = () => prior() + 1000 * n;
          window.dispatchEvent(new Event("beforeprint"));
        }""", seconds)
        expect(page.locator("#windowText")).to_contain_text("만료")
        expect(page.locator("#tasks input:checked")).to_have_count(count - 2)
        expect(page.locator("#verdict")).not_to_contain_text("모두 확인했습니다")
        ready(page)
    choose(page, "local")
    page.locator("#cancel").click()
    expect(page.locator('[value="live"]')).to_be_checked()
    expect(page.locator("#remaining")).to_have_text("현장 확인 완료")
    inspect(page, live)
    expect(page.locator("#tasks input:checked")).to_have_count(0)
    boxes.first.check()
    inspect(page, dict(live, routes="failed", https=["api_route"], ok=False))
    locked(page)
    expect(page.locator("#problems")).to_contain_text("/v1/")
    for bad in (previous, dict(live, edition=other), dict(live, production_approved=True),
                dict(live, ok=1), dict(live, internal=["web"]), dict(live, extra="text"),
                compact(live).replace("{", '{"ok":false,', 1), "not-a-field"):
        inspect(page, live)
        boxes.first.check()
        inspect(page, bad, rejected=True)
        locked(page)

    page.reload()
    choose(page, edition)
    source = page.locator("#fileReview")
    source.set_input_files(path)
    expect(page.locator("#reference")).to_be_visible()
    expect(page.locator("#priorItems li")).to_have_count(count)
    locked(page)
    page.emulate_media(media="print")
    for selector in ("#input", "#reference", "#command", "#loadReview"):
        expect(page.locator(selector)).to_be_hidden()
    expect(page.locator("#verdict")).to_be_visible()
    page.emulate_media(media="screen")
    choose(page, "live")
    inspect(page, live)
    boxes.first.check()
    wrong = [dict(row, edition=other), dict(row, version=kit.review.VERSION), dict(row, schema="other"),
             dict(row, selected=labels[-1:]), dict(row, selected=["not-a-field"]),
             dict(row, saved=None), dict(row, approval=True)]
    invalid = [json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode() for item in wrong]
    for body in [*invalid, b"x" * 4097, b"null", b""]:
        source.set_input_files({"name": "import.json", "mimeType": "application/json", "buffer": body})
        expect(page.locator("#fileNotice")).to_contain_text("JSON만")
        expect(page.locator("#tasks input:checked")).to_have_count(1)
        expect(page.locator("#reference")).to_be_hidden()
    choose(page, "local")
    page.locator("#agree").click()
    locked(page)
    return count


def check(media):
    folder = media / kit.FOLDER
    receipt = kit.build(folder, check=True)
    uri = (folder / "START.html").as_uri()
    failures, checkpoints, commands = [], {}, {}
    with TemporaryDirectory(prefix="ag-site-history-") as directory, sync_playwright() as pw:
        temp = Path(directory).resolve()
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=True, locale="ko-KR")
            ctx.route("**/*", lambda r: r.continue_() if r.request.url == uri else r.abort())
            ctx.on("request", lambda r: failures.append(r.resource_type) if r.url != uri else None)
            page = ctx.new_page()
            page.set_default_timeout(4500)
            page.on("pageerror", lambda error: failures.append(str(error)[:100]))
            page.on("console", lambda msg: failures.append(msg.type) if msg.type == "error" else None)
            page.goto(uri)
            for edition in EDITION:
                checkpoints[edition] = exercise(page, edition, temp)
            page.reload()
            for target in ("start", "result", "classroom", "finish"):
                page.locator(f'nav a[href="#{target}"]').press("Enter")
                expect(page.locator("#" + target)).to_be_in_viewport()
            layouts = 0
            for width, theme, edition, scope in product(WIDTHS, THEMES, EDITION, ("local", "live")):
                page.set_viewport_size({"width": width, "height": 900})
                page.emulate_media(color_scheme=theme)
                choose(page, edition)
                choose(page, scope)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (width, theme, edition)
                assert page.locator("nav a, .choices label, button:visible, #tasks label, summary:visible").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().height>=44 && el.scrollWidth<=el.clientWidth+1)")
                command = page.locator("#command").text_content()
                assert command.count(kit.COMMAND + ' --root "$root" --expect ' + edition) == (2 if scope == "live" else 1)
                assert commands.setdefault(edition + "-" + scope, command) == command
                layouts += 1
            for command in commands.values():
                subprocess.run(["/bin/bash", "-n"], input=command, text=True, check=True, env={"PATH": "/usr/bin:/bin"})
            assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
            assert not failures, failures
            version = browser.version
            ctx.close()
    assert not temp.exists() and kit.build(folder, check=True) == receipt
    return dict(receipt, passed=True, chrome=version, live_installations=0, external_requests=0, layouts=layouts,
                tasks=checkpoints, rejected_reports_per_edition=8, rejected_notes_per_edition=10,
                replayed_route_flags=RECORDS, synthetic_failures=True, temporary_removed=True,
                timer_expiry=True, notes_read_only=True, print_layout=True, keyboard_navigation=True,
                commands={key: sha256(text.encode()).hexdigest() for key, text in commands.items()})


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(cli.parse_args().media), sort_keys=True, indent=2))
