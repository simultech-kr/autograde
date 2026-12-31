"""Exercise the .55 START.html offline with Chrome, actual kits and recorded synthetic Ubuntu trials."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
import check_station_one_guide as ui
from check_station_one_files import choose
from scripts import station55_guide as guide, station55_receipts as receipts
from scripts.delivery_signature.verify import _unique
from scripts.station55_diagnostics import GUIDANCE
from scripts.station_one_entry import ERRORS

ARM = ROOT / "docs/testing/assets/portal55/ubuntu-install"
ADVICE = ERRORS | GUIDANCE


def check_layout(page, records, captures):
    assert page.locator("nav a").evaluate_all("links=>links.map(a=>a.hash.slice(1))") == list(ui.STEPS)
    assert page.inner_text("header span") == guide.VERSION
    count, commands = 0, {}
    for width, theme in product(ui.WIDTHS, ui.THEMES):
        page.set_viewport_size({"width": width, "height": 840})
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == theme
        baseline = None
        for step in ui.STEPS:
            ui.select_step(page, step)
            observation = page.evaluate(ui.MEASURE, ui.PROFILES)
            assert not observation["errors"], (width, theme, step, observation["errors"])
            for state in observation["states"]:
                baseline = baseline or state["menu"]
                assert state["menu"] == baseline, (width, theme, step, "menu shifted")
                ed, cpu, run, install = [state[k] for k in ("edition", "cpu", "run", "install")]
                row = records[ed, cpu]
                folder = f"practice55-{ed}-{cpu}-{run}"
                assert state["name"] == row["file"] and state["pin"] == row["sha256"]
                assert state["size"] == f"{row['size']/1048576:.1f} MiB"
                assert state["path"] == state["result"] == f"~/{folder}" and state["step"] == step
                count += 1
                body = state["code"]
                if step == "result":
                    assert not body
                    continue
                key = step, ed, cpu, run, install
                assert commands.setdefault(key, body) == body
                command = {"verify": "--verify-only", "preflight": "--preflight",
                           "rehearse": f'--rehearse "$HOME/{folder}"'}[step]
                assert f'KIT="$HOME/media55/{row["file"]}"' in body and f'PIN="{row["sha256"]}"' in body
                assert body.index("sha256sum -c -") < body.index('python3.12 -ISB "$KIT" ' + command)
                assert f'test "$(dpkg --print-architecture)" = "{cpu}"' in body
                assert ("--install-grader" in body) == (step == "rehearse" and install)
    assert len(commands) == 48 and count == len(ui.WIDTHS) * len(ui.THEMES) * len(ui.PROFILES) * 5
    for body in commands.values():
        subprocess.run(["/bin/bash", "--noprofile", "--norc", "-n"], input=body.encode(), env={},
                       check=True, capture_output=True, timeout=5)
    ui.controls(page, captures)
    return dict(views=count, widths=ui.WIDTHS, themes=ui.THEMES, steps=ui.STEPS, syntax_checks=len(commands),
                menu_shifts=0, clipped_labels=0, horizontal_overflow=0, keyboard=True, registration_opt_in_reset=True,
                clipboard="mock success and denial")


def check_help(page, captures):
    rows = page.locator("#issues details")
    codes = rows.locator("code").all_text_contents()
    assert dict(zip(codes, rows.locator("p").all_text_contents(), strict=True)) == ADVICE
    assert len(codes) == len(ADVICE)
    for width, height, theme in ((320, 740, "dark"), (640, 320, "light"), (1100, 840, "light")):
        page.set_viewport_size({"width": width, "height": height})
        page.emulate_media(color_scheme=theme)
        initial = page.text_content("#code")
        page.locator("#help-open").focus()
        page.keyboard.press("Enter")
        expect(page.locator("#help-filter")).to_be_focused()
        assert not page.input_value("#help-filter")
        # Every code and its advice must fit. Expand all rows to catch long content off screen.
        assert rows.evaluate_all("""rows=>rows.every(row=>{
            row.open=true;
            return row.scrollWidth<=row.clientWidth+1 && row.querySelector('summary').offsetHeight>=44 &&
                   row.querySelector('p').textContent.trim().length>0;
        })""")
        assert page.evaluate("document.getElementById('help').scrollWidth<=document.getElementById('help').clientWidth")
        page.fill("#help-filter", "z-no-match")
        expect(page.locator("#help-count")).to_contain_text("없습니다")
        assert not page.locator("#issues details:visible").count()
        page.fill("#help-filter", " RESTORE_FAILED ")
        expect(page.locator("#issues details[open] code")).to_have_text("restore_failed")
        expect(page.locator("#issues details[open] p")).to_be_visible()
        if width == 320:
            captures["help-320.png"] = page.screenshot(animations="disabled")
        page.fill("#help-filter", "")
        assert page.locator("#issues details:visible").count() == len(codes)
        page.locator("#issues summary").first.focus()
        page.keyboard.press("Space")
        expect(page.locator("#issues details[open] p")).to_be_visible()
        if width == 320:
            page.click("#help-close")
        else:
            page.keyboard.press("Escape")
        expect(page.locator("#help")).not_to_be_visible()
        expect(page.locator("#help-open")).to_be_focused()
        assert page.text_content("#code") == initial
    return dict(diagnostic_codes=len(codes), filter_and_keyboard=True)


def pick(page, data, passes, name="rehearsal.json"):
    choose(page, "report", dict(name=name, mimeType="application/json", buffer=data), passes)
    if passes:
        status = page.inner_text("#report-status")
        assert all(word in status for word in ("로그인 쿠키 분리", "이력 복원", "403", "최신 60점", "이전 최고 100점"))


def check_receipts(page, captures):
    ui.select_step(page, "result")
    evidence = json.loads((ARM / "verified.json").read_bytes())
    assert evidence["release"] == guide.VERSION and evidence["ok"] is True and evidence["synthetic"] is True
    assert evidence["production_approved"] is False and evidence["external_google_account_tested"] is False
    negatives = 0
    for edition in ("standard", "google"):
        page.select_option("#edition", edition)
        page.select_option("#cpu", "arm64")
        filename = edition + ".json"
        raw = (ARM / filename).read_bytes()
        assert sha256(raw).hexdigest() == evidence["receipts"][filename]
        record = json.loads(raw)
        receipts.validate(record, edition, "ubuntu-arm64")
        assert raw == receipts.encode(record)
        page.set_viewport_size({"width": 1100, "height": 840})
        pick(page, raw, True)
        if edition == "standard":
            page.mouse.move(0, 0)
            page.evaluate("window.scrollTo(0,0)")
            captures["verified-report.png"] = page.screenshot(full_page=True, animations="disabled")
        page.select_option("#cpu", "amd64")
        assert not page.inner_text("#report-status")
        pick(page, raw, False)
        page.select_option("#cpu", "arm64")
        page.select_option("#edition", "google" if edition == "standard" else "standard")
        pick(page, raw, False)
        page.select_option("#edition", edition)
        page.set_viewport_size({"width": 320, "height": 750})
        pick(page, raw, False, "other.json")
        negatives += 3
        for original, replacement in (
            ('"split": true', '"split": false'), ('"path": "/instructor/login"', '"path": "/"'),
            ('"http_only": true', '"http_only": false'), ('"secure": true', '"secure": false'),
            ('"strict": true', '"strict": false'), ('"grant_from_backup": true', '"grant_from_backup": false'),
            ('"local_time_verified": true', '"local_time_verified": false'),
            ('"faculty_history_denied": 403', '"faculty_history_denied": 200'),
            ('"installed_sources_matched": true', '"installed_sources_matched": false'),
            ('"mfa_login": true', '"mfa_login": false'),
            ('"production_approved": false', '"production_approved": true'),
            ('"external_google_account_tested": false', '"external_google_account_tested": true'),
            ('"synthetic": true', '"synthetic": false'),
        ):
            # Change the last occurrence to challenge the second (restored) startup specifically.
            before, match, after = raw.rpartition(original.encode())
            assert match
            altered = before + replacement.encode() + after
            assert not page.evaluate("r=>accountChecks(r,profiles[r.edition+'/arm64'])", json.loads(altered))
            pick(page, altered, False)
            negatives += 1
        for bad in (raw.replace(b'"previous_best": 100', b'"previous_best": 60'),
                    raw.replace(b'"restored": true', b'"restored": false'),
                    raw.replace(b'"ok": true', b'"ok": false,\n  "ok": true'),
                    raw.replace(b'"elapsed_seconds": ', b'"elapsed_seconds": -'),
                    raw.replace(b'"installed": true', b'"installed": 1'),
                    b'{"leak":"SYNTHETIC-ACTIVITY",'+raw[1:], raw+b" ", b"x"*65537, b"\xff"):
            assert bad != raw
            pick(page, bad, False)
            negatives += 1
        # A generated reference checks compatibility only. This does not establish an x86 test pass.
        page.select_option("#cpu", "amd64")
        fixture = dict(receipts.expected(edition, "ubuntu-amd64"), elapsed_seconds=123.4)
        receipts.validate(fixture, edition, "ubuntu-amd64")
        pick(page, receipts.encode(fixture), True)
        page.select_option("#run", "03" if edition == "standard" else "02")
        assert not page.inner_text("#report-status")
    page.reload()
    page.wait_for_selector("#report-open")
    assert not page.inner_text("#report-status")
    assert not page.evaluate("localStorage.length||sessionStorage.length")
    return dict(arm64_recorded_reports=2, amd64_contract_examples=2, result_inputs_rejected=negatives)


def check_vm(page, records, paths, cpu):
    """Replay the exact receipt bytes from a checked run55 record, for either or both editions."""
    editions = set()
    if paths:
        ui.select_step(page, "result")
    for path in paths:
        data = json.loads(path.read_bytes(), object_pairs_hook=_unique)
        assert data["release"] == guide.VERSION and data["target"] == "ubuntu-" + cpu
        assert data["rehearsal_passed"] is True and data["synthetic"] is True and data["virtual_machine"] is True
        assert data["production_approved"] is False and data["external_google_account_tested"] is False
        assert data["tcg"] is (cpu == "amd64") and data["native_hardware"] is False
        assert data["trials"] and data["trials"].keys() == data["preflights"].keys()
        for edition, record in data["trials"].items():
            assert edition not in editions
            row = records[edition, cpu]
            assert data["media_sha256"]["media55/" + row["file"]] == row["sha256"]
            trial = record["trial"]
            receipts.validate(trial, edition, data["target"])
            raw = receipts.encode(trial)
            assert sha256(raw).hexdigest() == record["rehearsal_sha256"]
            assert sha256(receipts.render(trial)).hexdigest() == record["html_sha256"]
            page.select_option("#cpu", cpu)
            page.select_option("#edition", edition)
            pick(page, raw, True)
            editions.add(edition)
    return sorted(editions)


def check_files(page, records, folder, captures):
    ui.select_step(page, "verify")
    for (edition, cpu), row in records.items():
        page.select_option("#edition", edition)
        page.select_option("#cpu", cpu)
        assert not page.inner_text("#kit-status")
        choose(page, "kit", folder / row["file"], True)
        if (edition, cpu) == ("standard", "amd64"):
            page.mouse.move(0, 0)
            page.evaluate("window.scrollTo(0,0)")
            captures["verified-file.png"] = page.screenshot(full_page=True, animations="disabled")
    sample = records["google", "arm64"]
    choose(page, "kit", dict(name=sample["file"], mimeType="application/octet-stream", buffer=b"short"), False)
    with TemporaryDirectory() as tmp:
        impostor = Path(tmp) / sample["file"]
        with impostor.open("xb") as f:
            f.truncate(sample["size"])
        choose(page, "kit", impostor, False)
        expect(page.locator("#kit-status")).to_contain_text("지문이 다릅니다")
    choose(page, "kit", folder / records["standard", "amd64"]["file"], False)
    return dict(sibling_archives_verified=4, wrong_kit_inputs_rejected=3)


def inspect(path, output, arm_verified=(), amd_verified=()):
    if output.exists() or output.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("Use a regular START.html and a new evidence directory")
    path = path.resolve(strict=True)
    records = {}
    for ed, cpu in guide.shared.PROFILES:
        kit = path.parent / f"Autograde-Practice-{guide.VERSION}-{ed}-ubuntu-{cpu}.pyz"
        assert not kit.is_symlink() and kit.is_file() and 0 < kit.stat().st_size < 210 << 20
        with kit.open("rb") as f:
            fingerprint = file_digest(f, "sha256").hexdigest()
        records[ed, cpu] = dict(file=kit.name, edition=ed, cpu=cpu, size=kit.stat().st_size, sha256=fingerprint)
    url = path.as_uri()
    body = path.read_bytes()
    assert body == guide.render(list(records.values()), receipts.result_pins(), ADVICE)
    captures, issues = {}, []
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(locale="ko-KR", offline=True, reduced_motion="reduce", service_workers="block")
        context.set_default_timeout(10000)
        context.add_init_script(ui.MOCK)
        context.on("request", lambda req: issues.append("external") if req.url.split("#")[0] != url else None)
        page = context.new_page()
        page.on("pageerror", lambda _: issues.append("page error"))
        page.on("console", lambda m: issues.append("console") if m.type == "error" else None)
        page.on("websocket", lambda _: issues.append("websocket"))
        page.goto(url)
        summary = check_layout(page, records, captures)
        summary.update(check_help(page, captures))
        summary.update(check_files(page, records, path.parent, captures))
        summary.update(check_receipts(page, captures))
        summary.update(arm64_single_file_trials=check_vm(page, records, arm_verified, "arm64"),
                       amd64_emulated_single_file_trials=check_vm(page, records, amd_verified, "amd64"))
        version = browser.version
        context.close()
        browser.close()
    assert not issues, issues[:2]
    summary.update(release=guide.VERSION, guide_sha256=sha256(body).hexdigest(), chrome=version, errors=0,
                   external_requests=0, commands_executed=False, rehearsal_run=False, synthetic=True,
                   production_approved=False, external_google_account_tested=False, screenshots=sorted(captures))
    output.mkdir(mode=0o700)
    for name, data in captures.items():
        (output / name).write_bytes(data)
    (output / "guide-layout.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--guide", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--arm-verified", type=Path, action="append", help="Checked run55.py full ARM64 JSON")
    parser.add_argument("--amd-verified", type=Path, action="append", help="Checked run55.py full x86 TCG JSON")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions.")
    os.umask(0o077)
    inspect(args.guide, args.output, args.arm_verified or (), args.amd_verified or ())
