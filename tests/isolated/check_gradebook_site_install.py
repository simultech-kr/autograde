"""Run the published Bash commands against a disposable Mac installation, live and stopped."""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
from pathlib import Path
import platform
import secrets
import subprocess
import sys
import traceback
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
import check_gradebook_release as release
import check_rubric_installation as kit
import gradebook_site_trial as trial
from check_installed_shared_seat import IMAGE
from check_mac_pair import _size
from scripts import build_gradebook_site as site
from scripts.check_gradebook_site import ROUTES
from scripts.qa_files import _cli_path, _read


@contextmanager
def screen(folder):
    errors = []
    uri = (folder / "START.html").as_uri()
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=False, locale="ko-KR")
        ctx.route("**/*", lambda r: r.continue_() if r.request.url == uri else r.abort())
        ctx.on("request", lambda r: errors.append(r.resource_type) if r.url != uri else None)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.on("console", lambda m: errors.append(m.type) if m.type == "error" else None)
        page.set_default_timeout(3500)
        page.goto(uri)
        yield page
        ctx.close()
        assert not errors


def run_command(folder, page, app, edition, state):
    """Execute only the internally assembled, read-back verified commands on the loopback fixture."""
    assert site.build(folder, check=True)["verified"]
    page.locator(f'input[name="edition"][value="{edition}"]').check()
    live = state in ("passed", "failed")
    scope = "live" if live else "local"
    page.locator(f'input[name="scope"][value="{scope}"]').check()
    command = page.locator("#command").text_content()
    assert command.count("--expect " + edition) == (2 if live else 1)
    assert ("--routes-stdin" in command) == live
    result = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", command],
                            input=(str(app.root)+"\n").encode(), env=app.env, cwd=folder,
                            capture_output=True, timeout=160)
    report = json.loads(result.stdout)
    assert result.stdout == (json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n").encode()
    print(edition, state, report["installation"], report["routes"], flush=True)
    success = state in ("passed", "not_checked")
    assert result.returncode == (0 if success else 1) and report["ok"] is success
    assert report["production_approved"] is False and report["release"] == site.VERSION
    assert report["edition"] == edition and report["installation"] == ("edition" if state == "other" else "verified")
    assert report["routes"] == ("not_checked" if state == "other" else state)
    page.locator("#input").fill(result.stdout.decode().strip())
    page.locator("#inspect").click()
    expect(page.locator("#error")).to_be_empty()
    expect(page.locator("#input")).to_have_value("")
    if live:
        for side in ["https", "internal"]:
            assert report[side] == ([] if success else list(ROUTES))
            expect(page.locator("#" + side + "Status")).to_have_text("8건 통과" if success else "8건 실패")
    else:
        assert report["internal"] is report["https"] is None
        expect(page.locator("#httpsStatus")).to_have_text("미점검")
    expect(page.locator("#fileStatus")).to_have_text("확인 필요" if state == "other" else "일치")
    page.locator("#reset").click()
    page.locator("#agree").click()
    expect(page.locator("#fileStatus")).to_have_text("확인 전")
    return report


def run(args):
    args.image = IMAGE
    with trial.attempt(args, "install", kit.exclusive_rehearsal) as (scratch, log):
        if scratch is None:
            print("Reused verified field check", args.operator, flush=True)
            return
        source = release.check(args.media)
        args.archive = release.location(args.media) / "portal" / f"Autograde-Portal-{args.operator}.zip"
        args.sha256 = source["editions"][args.operator]["installer_sha256"]
        # Spaces and Hangul are kept in the exact path consumed by the pasted command.
        folder = scratch / site.FOLDER
        built = site.build(folder)
        lab = scratch / "설치 시험"
        lab.mkdir(mode=0o700)
        app = kit.Installation(lab, args, log)
        app.install()
        app.accounts(secrets.token_urlsafe(28), secrets.token_urlsafe(28))
        with screen(folder) as page:
            other = "standard" if args.operator == "google" else "google"
            before = _read(app.root / "installation.json", 256 << 10)
            run_command(folder, page, app, other, "other")
            run_command(folder, page, app, args.operator, "not_checked")
            with app.serving():
                passed = run_command(folder, page, app, args.operator, "passed")
            failed = run_command(folder, page, app, args.operator, "failed")
            assert _read(app.root / "installation.json", 256 << 10) == before
        kit.check_ports()
        assert site.build(folder, check=True) == built and release.check(args.media) == source
        log.update(passed=True, production_approved=False, synthetic=True, report_live=passed, report_stopped=failed,
                   wrong_edition_rejected=True, local_files_only=True, active_unchanged=True, stopped=True,
                   kit=built, temporary_file_bytes=_size(scratch))
    print("Verified field check", args.operator, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("media", "offline", "output"):
        cli.add_argument("--" + flag, type=_cli_path, required=True)
    cli.add_argument("--operator", required=True, choices=release.EDITIONS)
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB on an Apple Silicon test Mac.")
    os.umask(0o077)
    try:
        run(cli.parse_args())
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__)[-7:]:
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        sys.exit(1)
