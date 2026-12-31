"""Test the local switch checklist using synthetic output from the actual archived grading CLI."""
from argparse import ArgumentParser
from contextlib import redirect_stderr
from copy import deepcopy
from hashlib import sha256
from html import unescape
from io import BytesIO, StringIO
from itertools import product
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src"), str(ROOT / "tests/unit"), str(ROOT / "tests/integration")]

from check_service_guide import PINS
from scripts import build_service_kit as kit
from scripts.operations_check import profile
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read

ASSETS = ROOT / "docs/testing/assets/grade226/review"
PAGE = "Autograde-Service-Review-81c570880dc0.html"
PIN = "98bca3d15d75cc4f042b603ee02ac11bc7351e94889e6a978dbb6c8170cc5a11"
SUMMARY = "1936783d063bfa949b5032d348aee86076f75dfecdaed6c691a51f6d21284bc9"
BEFORE = "2026-12-31T00:10:00Z"
AFTER = "2026-12-31T00:20:00Z"
PRIVATE = "PrivateFixtureMarker"
VERSIONS = tuple(kit.release.COMMITS[k][:12] for k in (1, 2))
WIDTHS = (320, 390, 560, 561, 760, 761, 1024, 1366)


def check_media(media):
    page = media / PAGE
    assert sha256(_read(page, 256 << 10)).hexdigest() == PIN
    for edition, pin in PINS.items():
        assert sha256(_read(media / (kit.name(edition) + ".zip"), kit.MAX)).hexdigest() == pin
    checker = _read(media / (kit.check.NAME + ".zip"), 1 << 20)
    assert sha256(checker).hexdigest() == kit.guide.DIAGNOSTIC
    return page, checker


def check_commands(page):
    """Intercept the PYZ call and check that repeating the second snippet won't replace a report."""
    before, after = [unescape(m) for m in re.findall("<pre><code>(.*?)</code></pre>", page.read_text(), re.S)]
    with TemporaryDirectory(prefix="review commands ") as home:
        stub = r'''set -eu
        root="$HOME/mock server"
        media="$HOME/service kit"
        python3.12() {
          [[ $# == 5 && "$1" = -ISB && "$2" = "$media/Autograde-Grading-Check-29-v3/check_grading.pyz"
          && "$3" = --root && "$4" = "$root" && "$5" = --json ]] || return 2
          echo "$fixture"
        }
        fixture=initial
        '''
        test = stub + before + "\nfixture=updated\n" + after + "\nfixture=changed\n" + after
        proc = subprocess.run(["/bin/bash", "-c", test], text=True, capture_output=True, timeout=5,
                              env={"HOME": home, "PATH": os.defpath}, cwd=home)
        assert proc.returncode != 0
        directory, = Path(home).iterdir()
        assert not directory.stat().st_mode & 0o077
        assert (directory / "before.json").read_text().strip() == "initial"
        assert (directory / "after.json").read_text().strip() == "updated"


def samples(media, checker):
    """Run the real PYZ, read-only on isolated synthetic course stores. No service is started."""
    import pytest
    import test_grading_check as fixture
    output = {}
    with ZipFile(BytesIO(checker)) as command:
        program = command.read(kit.check.NAME + "/" + kit.check.PROGRAM)
    for ed, number in product(PINS, (1, 2)):
        version = VERSIONS[number-1]
        source = media / ("Autograde-Portal-Review-" + version) / "candidate/portal"
        raw = _read(source / f"Autograde-Portal-{ed}.zip", 34 << 20)
        assert sha256(raw).hexdigest() == kit.release.INSTALLERS[ed, number]
        with ZipFile(BytesIO(raw)) as archive:
            digest = sha256(archive.read(ed + ".tar.gz")).hexdigest()
        files = verified_server(BytesIO(raw), ed, digest)
        sel = ["source/.autograde-source-manifest.json", *(
            f"source/src/autograde/{name}.py" for name in profile.MODULES)]
        sources = {(ed, number): {key: files[key] for key in sel}}
        del files, raw
        # The platform labels exercise accepted checker inputs, not a second OS installation.
        platform = "macos" if ed == "standard" else "ubuntu"
        request = SimpleNamespace(param=(ed, number, platform))
        with TemporaryDirectory(prefix="switch-review-") as temp, pytest.MonkeyPatch.context() as monkeypatch:
            root, h, _ = fixture.room.__wrapped__(Path(temp), sources, monkeypatch, request)
            path = root.parent / "grading-v3" / kit.check.PROGRAM
            fixture._put(path, program)
            cli = root, h, path
            waiting = fixture.invoke(cli, "--json")
            assert waiting["counts"]["waiting"] == 1 and waiting["status"] == "clear"
            for step in ("queued", "running"):
                h.state.transition_bundle_submission(fixture.SID, step)
            running = fixture.invoke(cli, "--json")
            assert running["counts"]["running"] == 1
            with redirect_stderr(StringIO()):
                retry = fixture.interrupt(h)
                interrupted = fixture.invoke(cli, "--json", code=1)
                fixture.retry_interrupted(h.state, **retry)
                assert h.processor.process(fixture.SID).state == "published"
            clear = fixture.invoke(cli, "--json")
            assert interrupted["status"] == "interrupted" and interrupted["counts"]["worker_interrupted"] == 1
            assert clear["status"] == "clear" and not any(clear["counts"].values())
            for key, row in (("clear", clear), ("waiting", waiting), ("running", running),
                             ("interrupted", interrupted)):
                assert (row["scope"], row["platform"], row["release"], row["edition"]) == (
                    "institution", platform, version, ed)
                assert row["schema"] == "autograde.grading-check.v2" and row["production_approved"] is False
                assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", row["checked_at"])
                output[ed, number, key] = row
        assert not Path(temp).exists()
        for key in ("sandbox", "other"):
            with TemporaryDirectory(prefix="switch-review-") as temp, pytest.MonkeyPatch.context() as monkeypatch:
                root, h, _ = fixture.room.__wrapped__(Path(temp), sources, monkeypatch, request)
                path = root.parent / "grading-v3" / kit.check.PROGRAM
                fixture._put(path, program)
                if key == "sandbox":
                    h.grader.error = fixture.InfrastructureGradingError("runner_image_missing", PRIVATE)
                else:
                    h.builder.error = FileNotFoundError(PRIVATE)
                with redirect_stderr(StringIO()) as events:
                    h.processor.process(fixture.SID)
                fixture._put(root / "logs/portal.log", events.getvalue().encode())
                row = fixture.invoke((root, h, path), "--json", code=1)
                if key == "sandbox":
                    assert row["counts"]["sandbox_execution_failed"] == sum(row["events"].values()) == 1
                else:
                    assert row["status"] == "review" and row["counts"]["other_failures"] == 1
                assert PRIVATE not in json.dumps(row)
                output[ed, number, key] = row
            assert not Path(temp).exists()
    assert len(output) == 24
    return output


def layout(page, screenshots, capture):
    for theme, width in product(("light", "dark"), WIDTHS):
        page.emulate_media(media="screen", color_scheme=theme)
        page.set_viewport_size(dict(width=width, height=950))
        assert page.evaluate("""() => [document.documentElement,...document.querySelectorAll(
            'main,section,button,a,label,h1,h2,select,table,pre,summary')].every(n=>n.scrollWidth<=n.clientWidth+1)"""), (theme, width)
        if capture and theme == "light" and width == 1366:
            page.evaluate("scrollTo(0,0)")
            screenshots["review.png"] = page.screenshot(full_page=True)
    page.emulate_media(media="screen", color_scheme="light")
    page.set_viewport_size(dict(width=1366, height=950))


def browser_test(browser, inputs, media, path, capture):
    errors, requested, images = [], [], {}
    ctx = browser.new_context(offline=True, locale="ko-KR", service_workers="block")
    try:
        page = ctx.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("request", lambda req: requested.append(req.url))
        page.set_default_timeout(3500)
        page.goto(path.as_uri())
        q = page.locator
        for link in q("a[href^='#']").all():
            assert q(link.get_attribute("href")).count() == 1

        def state(kind):
            try:
                q(f'#status[data-state="{kind}"]').wait_for(state="attached")
            except Exception:
                raise AssertionError((kind, q("#status").get_attribute("data-state"),
                                      q("#status").inner_text()[:150])) from None
            assert q("#status").is_visible()
            assert q("table").is_visible() == (kind in ("match", "attention"))
            if kind not in ("match", "attention"):
                assert q("table tbody tr").count() == 0

        def files(which):
            return q("#" + which).evaluate("(el)=>el.files.length")

        def empty():
            state("empty")
            assert all(files(k) == 0 for k in ("kit", "before", "after"))
            assert q("#before").is_disabled() and q("#after").is_disabled()

        def upload(which, data, result):
            body = data if isinstance(data, bytes) else json.dumps(data, sort_keys=True).encode()
            q("#" + which).set_input_files(dict(name=which + ".json", mimeType="application/json", buffer=body))
            state(result)

        def sample(key="clear", *, after=False):
            n = 2 if after else 1
            if direction == "rollback":
                n = 3 - n
            return dict(deepcopy(inputs[edition, n, key]), checked_at=AFTER if after else BEFORE)

        def reset_results():
            other = "upgrade" if direction == "rollback" else "rollback"
            for choice in (other, direction):
                q("#direction").select_option(choice)
                state("ready")
                assert files("kit") == 1 and not files("before") and not files("after")

        def check_values(a, b):
            def totals(key):
                row = sample(key)["counts"]
                return (row["waiting"], row["running"], row["worker_interrupted"] + row["sandbox_execution_failed"],
                        row["other_failures"])
            expected = []
            for left, right in zip(totals(a), totals(b), strict=True):
                delta = right - left
                expected.extend((str(left), str(right), f"+{delta}" if delta > 0 else str(delta)))
            assert q("table tbody td").all_text_contents() == expected

        def defer_result(method):
            # Delay one real read or checksum until the operator has changed the selection.
            page.evaluate("""name => {
              const obj = name === "text" ? File.prototype : crypto.subtle;
              const apply = obj[name];
              let ready;
              window.deferred = new Promise(r => {ready = r;});
              obj[name] = async function(...args) {
                obj[name] = apply;
                const value = await apply.call(this, ...args);
                return new Promise(res => {
                  window.resume = () => { res(value); return new Promise(r => requestAnimationFrame(r)); };
                  ready(true);
                });
              };
            }""", method)

        empty()
        for item in q("summary").all():
            item.focus()
            page.keyboard.press("Enter")
        layout(page, images, False)
        for item in q("summary").all():
            item.click()
        failures = attention = success = invalid_zip = 0
        for edition in PINS:
            wrong, = (ed for ed in PINS if ed != edition)
            q("#edition").select_option(edition)
            empty()
            correct = media / (kit.name(edition) + ".zip")
            assert q("#digest").text_content() == PINS[edition]
            assert correct.name in q("#expected").inner_text()
            q("#kit").set_input_files(str(media / (kit.name(wrong) + ".zip")))
            state("error")
            assert q("#before").is_disabled() and q("#after").is_disabled()
            invalid_zip += 1
            # Keep both expected name and length. The digest must control the outcome.
            raw = _read(correct, kit.MAX)
            changed = raw[:-1] + bytes([raw[-1] ^ 1])
            q("#kit").set_input_files(dict(name=correct.name, mimeType="application/zip", buffer=changed))
            state("error")
            assert q("#before").is_disabled() and q("#after").is_disabled()
            invalid_zip += 1
            q("#kit").set_input_files(str(correct))
            state("ready")
            assert q("#before").is_enabled() and q("#after").is_enabled()
            for direction in ("upgrade", "rollback"):
                q("#direction").select_option(direction)
                state("ready")
                assert not files("before") and not files("after")
                upload("before", sample(), "partial")
                upload("after", sample(after=True), "match")
                check_values("clear", "clear")
                success += 1
                if edition == "standard" and direction == "upgrade":
                    layout(page, images, False)
                    page.emulate_media(media="print")
                    assert q("input:visible").count() == 0 and q("table").is_visible()
                    page.emulate_media(media="screen")
                for first, last in (("waiting", "waiting"), ("running", "running"),
                                    ("interrupted", "interrupted"), ("waiting", "clear"),
                                    ("sandbox", "sandbox"), ("other", "other"),
                                    ("interrupted", "sandbox"), ("running", "interrupted")):
                    reset_results()
                    upload("before", sample(first), "partial")
                    upload("after", sample(last, after=True), "attention")
                    check_values(first, last)
                    if first == "running" and last == "interrupted" and edition == "standard" and direction == "upgrade":
                        layout(page, images, capture)
                    attention += 1
                needed = sample(after=True)
                corruptions = [
                    dict(needed, edition=wrong), dict(needed, release=sample()["release"]),
                    dict(needed, checked_at="2026-12-30T12:59:00Z"),
                    dict(needed, checked_at="2026-02-31T12:00:00Z"),
                    dict(needed, platform="ubuntu" if needed["platform"] == "macos" else "macos"),
                    dict(needed, production_approved=True), dict(needed, schema="autograde.grading-check.v1"),
                    dict(needed, scope="course"), dict(needed, events={}), dict(needed, status="review"),
                    dict(needed, counts=dict(needed["counts"], running=True)),
                    dict(needed, counts=dict(needed["counts"], waiting=-1)),
                    dict(needed, private=PRIVATE), b"not-json",
                    dict(needed, checked_at=BEFORE), dict(needed, counts=dict(needed["counts"], waiting=1001)),
                    b'{"status":"clear",' + json.dumps(needed).encode()[1:], b" " * 16385,
                ]
                for n, invalid in enumerate(corruptions):
                    reset_results()
                    upload("before", sample(), "partial")
                    try:
                        upload("after", invalid, "error")
                    except AssertionError as exc:
                        raise AssertionError((edition, direction, n, str(exc))) from None
                    assert PRIVATE not in q("body").inner_text()
                    failures += 1
            q("#edition").select_option(wrong)
            empty()
            defer_result("digest")
            q("#kit").set_input_files(str(media / (kit.name(wrong) + ".zip")))
            assert page.evaluate("Promise.race([window.deferred,new Promise(r=>setTimeout(()=>r(false),3500))])")
            state("checking")
            q("#edition").select_option(edition)
            page.evaluate("window.resume()")
            empty()
            q("#kit").set_input_files(str(correct))
            state("ready")
            q("#direction").select_option(direction)
            upload("before", sample(), "partial")
            defer_result("text")
            q("#after").set_input_files(dict(name="after.json", mimeType="application/json",
                                             buffer=json.dumps(sample(after=True)).encode()))
            assert page.evaluate("Promise.race([window.deferred,new Promise(r=>setTimeout(()=>r(false),3500))])")
            reset_results()
            page.evaluate("window.resume()")
            state("ready")
            upload("after", sample(after=True), "partial")
            upload("before", sample(), "match")
            q("#reset").click()
            empty()
        assert not errors and requested == [path.as_uri()], (errors, requested)
        assert not ctx.cookies() and not ctx.storage_state()["origins"]
        assert page.evaluate("() => localStorage.length + sessionStorage.length") == 0
        assert page.evaluate("""async () => (await indexedDB.databases()).length===0 &&
                        (!globalThis.caches || (await caches.keys()).length===0)""")
    finally:
        ctx.close()
    return dict(verified_pairs=success, invalid_zip=invalid_zip, rejected_reports=failures,
                attention_pairs=attention, late_results_ignored=4, after_first_pairs=2,
                external_requests=0, browser_storage=0, chrome=browser.version,
                widths=WIDTHS, themes=["light", "dark"], layouts=len(WIDTHS)*6, print=True, keyboard=True,
                image_sha256={key: sha256(raw).hexdigest() for key, raw in images.items()}), images


def run(media, path, checker, screenshots):
    from playwright.sync_api import sync_playwright
    check_commands(path)
    inputs = samples(media, checker)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            checks, images = browser_test(browser, inputs, media, path, screenshots is not None)
        finally:
            browser.close()
    if screenshots:
        screenshots.mkdir(mode=0o700)
        for filename, data in images.items():
            with (screenshots / filename).open("xb") as stream:
                stream.write(data)
    return dict(browser=checks, checker_samples=len(inputs), synthetic=True,
                controlled_timestamps=True, fixture_copies_removed=True, shell_guard=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--screens", type=_cli_path)
    mode.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode):
        cli.error("Use -IB with assertions.")
    os.umask(0o077)
    page, checker = check_media(args.media)
    proof = dict(page=PAGE, page_sha256=PIN, kits=PINS, checker=kit.guide.DIAGNOSTIC, production_approved=False)
    if args.verify:
        raw = _read(ASSETS / "summary.json", 8192)
        assert sha256(raw).hexdigest() == SUMMARY
        saved = json.loads(raw)
        assert all(saved[k] == v for k, v in proof.items())
        assert sha256(_read(ASSETS / "review.png", 1 << 20)).hexdigest() == saved["browser"]["image_sha256"]["review.png"]
        proof = saved
    else:
        proof.update(run(args.media, page, checker, args.screens))
    print(json.dumps(proof, sort_keys=True))
