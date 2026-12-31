"""Use a byte-verified local candidate to exercise an offline classroom handoff.

Only synthetic, disposable HTTPS listeners on loopback are used. No campus credentials,
student data, system trust changes or contact with the supplied institution are needed.
"""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/unit"), str(ROOT / "src")]
from playwright.sync_api import sync_playwright
from pytest import MonkeyPatch
from scripts import build_site55 as kit
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _require
from site55_loopback import _listener, _populate
from test_public_tls_probe import _tls_server


def observe(path, tool, page, pin):
    with MonkeyPatch.context() as mp:
        _tls_server(path, mp, ends=25, include_localhost=True)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(path / "leaf.pem", path / "leaf.key")
    env = dict(HOME=str(path), SSL_CERT_FILE=str(path / "ca.pem"), PATH=os.defpath, LANG="en_US.UTF-8")

    def run(*args, status=0):
        run = subprocess.run([sys.executable, "-ISB", tool, *flags, *args, "--json"],
                             cwd=path, env=env, timeout=45, capture_output=True, stdin=subprocess.DEVNULL)
        assert run.returncode == status and not run.stderr
        assert not any(s in run.stdout for s in (b"PRIVATE", b"127.0.0.1", b"csrf", b"https://"))
        row = json.loads(run.stdout)
        assert row["production_approved"] is False
        return row

    def record(n, broken=False):
        row = run("--seat", str(n), status=2 if broken else 0)
        name = path / f"seat-{n:02d}-{row['run']}.json"
        assert row["seat"] == n and row["passed"] is not broken and json.loads(name.read_bytes()) == row
        return name

    with _listener(tls) as (portal, web, pages), _listener(tls) as (api, service, calls):
        _populate(web, service, api)
        page.fill("#portal", portal)
        page.fill("#api", api)
        page.fill("#room-size", "40")
        page.click("#start")
        page.wait_for_selector("#command")
        visit = page.inner_text("#visit")
        assert re.fullmatch("[a-f0-9]{32}", visit)
        flags = ["--portal-url", portal, "--api-url", api, "--visit", visit, "--room-size", "40"]
        for os_name, prefix in (("windows", "py -3.12 -ISB .\\"), ("linux", "python3.12 -ISB "),
                                ("mac", "python3.12 -ISB ")):
            page.select_option("#os", os_name)
            command = page.inner_text("#command")
            assert pin in command and prefix + tool.name + " " + " ".join(flags) + " --ask-seat" in command
        good = [record(n) for n in range(1, 37)]
        service["/v1/healthz"] = (200, "application/json", '{"status":"ready"}', {})
        broken = [record(n, True) for n in (37, 38)]
        _populate(web, service, api)
        web["/instructor/login"][3].pop("Set-Cookie")
        broken.append(record(39, True))
        _populate(web, service, api)
        fixed = [record(n) for n in range(37, 41)]
        assert len(pages + calls) == 43 * 11
        assert not any(h.get("Authorization") or h.get("Cookie") for _, h in pages + calls)
    mixed, final = good + broken, good + fixed
    result = run("--compare", *reversed(mixed), status=2)
    assert result["missing"] == [40] and result["affected"] == [37, 38, 39]
    assert result["checks"]["ide_api"]["37"] == result["checks"]["ide_api"]["38"] == "invalid_response"
    assert result["checks"]["instructor_login"]["39"] == "cookie_policy"
    assert run("--compare", broken[0], fixed[0], status=1)["error"] == "duplicate"
    assert run("--compare", *final)["passed"]
    return mixed, final, (portal, api, visit)


def exercise(page, mixed, final, settings):
    def load(*files):
        page.locator("#files").set_input_files(list(reversed(files)))

    def count(state, n):
        assert page.locator(f'#grid [data-state="{state}"]').count() == n
        assert page.locator("#count-" + state).inner_text() == str(n)

    def no_overflow():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    def shot():
        return page.screenshot(animations="disabled")

    page.click('nav a[href="#compare"]')
    load(*mixed)
    page.wait_for_selector('#grid [data-seat="39"][data-state="attention"]')
    count("attention", 3)
    count("missing", 1)
    count("ok", 36)
    no_overflow()
    images = {"classroom.png": shot()}
    page.click('[data-filter="attention"]')
    assert page.locator("#grid button").count() == 3
    page.click('#grid [data-seat="37"]')
    assert "invalid_response" in page.inner_text("#detail-checks .check:first-child")
    assert page.locator("#detail-checks .check").count() == 10
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    page.click('#grid [data-seat="39"]')
    assert "cookie_policy" in page.inner_text("#detail-checks .check:first-child")
    no_overflow()
    images["detail.png"] = shot()
    page.click("#detail-close")
    page.click('[data-filter="missing"]')
    page.click('#grid [data-seat="40"]')
    assert "40" in page.inner_text("#detail-checks")
    page.click("#detail-close")
    page.set_viewport_size({"width": 1366, "height": 900})
    page.emulate_media(color_scheme="light")
    load(*final)
    page.wait_for_selector('#grid [data-seat="40"][data-state="ok"]')
    count("ok", 40)
    assert page.is_enabled("#print")
    # Emulating print CSS alone does not dispatch beforeprint. Exercise the
    # native print cycle and inspect the summary before afterprint clears it.
    page.evaluate("""window.addEventListener('beforeprint', () => {
        window.printedSummary = document.querySelector('#printout').textContent;
    }, {once: true})""")
    assert page.pdf().startswith(b"%PDF-")
    assert "정상 40대" in page.evaluate("window.printedSummary")
    assert page.text_content("#printout") == ""
    load(mixed[36], final[36])
    page.wait_for_selector('#file-status[data-state="error"]')
    count("missing", 40)
    assert not page.is_enabled("#print")
    page.reload()
    page.click('nav a[href="#prepare"]')
    portal, api, visit = settings
    page.fill("#portal", portal)
    page.fill("#api", api)
    page.fill("#room-size", "40")
    page.click("#resume summary")
    page.fill("#resume-code", visit)
    page.click("#continue")
    page.wait_for_selector("#compare-title")
    load(*final)
    page.wait_for_selector('#grid [data-seat="40"][data-state="ok"]')
    count("ok", 40)
    page.click('nav a[href="#prepare"]')
    page.fill("#room-size", "39")
    assert page.inner_text("#visit") == "" and page.locator("#grid button").count() == 0
    return images


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--kit", required=True, type=_cli_path)
    parser.add_argument("--output", required=True, type=_cli_path)
    args = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
             and os.getuid() == os.geteuid() != 0, "Use Python 3.12 -IB")
    before = kit.build(args.kit, check=True, release=61)
    name = kit.identify(61)[1]
    pin = before["files"][name]["sha256"]
    with qa_run.attempt(args.output, args.kit) as (scratch, report):
        with sync_playwright() as runner:
            browser = runner.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport={"width": 1366, "height": 900}, locale="ko-KR",
                                          color_scheme="light", offline=True)
            page = context.new_page()
            errors, requests = [], []
            page.on("pageerror", lambda _: errors.append(True))
            page.on("request", lambda req: None if req.url.startswith("file:") else requests.append(True))
            page.goto((args.kit / "START.html").as_uri())
            images = exercise(page, *observe(scratch, args.kit / name, page, pin))
            assert not errors and not requests
            browser.close()
        assert before == kit.build(args.kit, check=True, release=61)
        for filename, data in images.items():
            with (args.output / filename).open("xb") as out:
                out.write(data)
            assert (args.output / filename).read_bytes() == data
        report.update(passed=True, production_approved=False, release=before["release"], tool_sha256=pin,
                      start_sha256=before["files"]["START.html"]["sha256"], synthetic=True, physical_seats=False,
                      loopback=True, browser_offline=True, external_requests=0, observed=43, total=40, healthy=36,
                      affected=[37, 38, 39], missing=[40], corrected=40, duplicate_refused=True,
                      print_verified=True, resume_verified=True,
                      images={key: kit.digest(data) for key, data in images.items()},
                      temporary_file_bytes=sum(p.stat().st_size for p in scratch.iterdir() if p.is_file()))


if __name__ == "__main__":
    os.umask(0o077)
    main()
