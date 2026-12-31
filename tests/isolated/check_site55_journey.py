"""Exercise the packaged Chrome guide, generated Bash commands and original JSON as one offline flow."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from playwright.sync_api import expect, sync_playwright
from pytest import MonkeyPatch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/unit"), str(ROOT / "src")]
from scripts import build_site55 as kit
from scripts.site55 import receipt
from scripts.site55.versions import RELEASES, identify
from site55_loopback import _listener, _populate
from test_public_tls_probe import _tls_server


def execute(page, root, portal, api, slot, visit, application, *, broken=False):
    page.select_option("#os", "mac")
    page.select_option("#seat", slot)
    name = f"seat-{slot}-{visit[:8]}.json"
    expect(page.locator("#filename")).to_have_text(name)
    text = page.locator("#command").text_content()
    expected = (f"python3.12 -ISB {application} --portal-url {portal} --api-url {api}"
                f" --visit {visit} --seat {slot} --report {name}")
    assert text.splitlines()[-2] == expected and receipt.ID.fullmatch(visit)
    assert kit.digest((root / application).read_bytes()) in text and "shasum -a 256" in text
    folder = root / (slot if not broken else "fault")
    folder.mkdir(mode=0o700)
    shutil.copyfile(root / application, folder / application)
    env = {"PATH": os.pathsep.join([str(Path(sys.executable).parent), "/usr/bin", "/bin"]),
           "HOME": str(folder), "LANG": "en_US.UTF-8", "SSL_CERT_FILE": str(root / "ca.pem")}
    # Only the locally re-rendered template and numeric loopback ports are used here.
    child = subprocess.run(["/bin/bash", "--noprofile", "--norc"], input=text.encode(), cwd=folder,
                           capture_output=True, timeout=40, env=env)
    assert child.returncode == (2 if broken else 0) and not child.stderr
    assert b"PRIVATE" not in child.stdout and b"127.0.0.1" not in child.stdout
    data = receipt.validate(receipt.read(folder / name), visit=visit, seat=slot,
                            target=receipt.fingerprint(visit, portal, api), now=int(time.time()))
    assert data["passed"] is not broken
    if broken:
        assert data["checks"]["instructor_login"] == "cookie_policy"
    return folder / name


def experiment(folder, *, release=55):
    version, application = identify(release)
    kit.build(folder, check=True, release=release)
    with TemporaryDirectory(prefix="ag-pair-") as tmp, sync_playwright() as engine, MonkeyPatch.context() as reader:
        reader.setattr(receipt, "VERSION", version)
        root = Path(tmp).resolve()
        for name, data in kit.files(release=release).items():
            (root / name).write_bytes(data)
        with MonkeyPatch.context() as mp:
            tls, _ = _tls_server(root, mp, ends=28)
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        errors = []
        context = browser.new_context(locale="ko-KR", offline=True, service_workers="block")
        context.set_default_timeout(8000)
        url = (root / "START.html").as_uri()
        context.on("request", lambda r: errors.append("request") if r.url.split("#")[0] != url else None)
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append("page"))
        with _listener(tls) as (portal, web, pages), _listener(tls) as (api, service, health):
            _populate(web, service, api)
            page.goto(url)
            page.fill("#portal", portal)
            page.fill("#api", api)
            page.click("#start")
            expect(page.locator("#command")).to_be_visible()
            visit = page.inner_text("#visit")
            a = execute(page, root, portal, api, "A", visit, application)
            b = execute(page, root, portal, api, "B", visit, application)
            web["/instructor/login"][3].pop("Set-Cookie")
            failed = execute(page, root, portal, api, "B", visit, application, broken=True)
            assert not any(h.get("Cookie") or h.get("Authorization") for _, h in pages + health)
            assert len(pages + health) == 33
        page.click('nav a[href="#compare"]')
        page.set_input_files("#file-A", a)
        page.set_input_files("#file-B", failed)
        expect(page.locator("#automatic")).to_have_attribute("data-state", "warn")
        expect(page.locator("#advice")).to_contain_text("cookie_policy")
        page.set_input_files("#file-B", b)
        expect(page.locator("#automatic")).to_have_attribute("data-state", "ok")
        expect(page.locator("#checks tr")).to_have_count(10)
        # A fresh browser context must be able to read the same pair without the servers.
        context.close()
        ctx = browser.new_context(locale="ko-KR", offline=True, service_workers="block")
        ctx.on("request", lambda r: errors.append("request") if r.url.split("#")[0] != url else None)
        page = ctx.new_page()
        page.on("pageerror", lambda _: errors.append("page"))
        page.set_default_timeout(8000)
        page.goto(url)
        assert not page.input_value("#portal") and not page.input_value("#api")
        page.fill("#portal", portal)
        page.fill("#api", api)
        page.click("#resume summary")
        page.fill("#resume-code", visit)
        page.click("#continue")
        expect(page.locator("#comparison")).to_be_visible()
        page.set_input_files("#file-B", b)
        page.set_input_files("#file-A", a)
        expect(page.locator("#automatic")).to_have_attribute("data-state", "ok")
        assert page.locator('#checks td[data-state="ok"]').count() == 20
        assert not errors
        chrome = browser.version
        browser.close()
        return dict(release=version, guide_sha256=kit.digest((root / "START.html").read_bytes()),
                    cli_sha256=kit.digest((root / application).read_bytes()), chrome=chrome, simulated_seats=2,
                    synthetic=True, physical_seats=False, approvals=False, production_approved=False,
                    external_requests=0, loopback_gets=33, generated_commands_run=3,
                    cookie_fault_detected=True, corrected_pair_verified=True, resumed_with_servers_offline=True)


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--release", type=int, choices=RELEASES, default=55)
    parser.add_argument("--kit", type=Path, required=True)
    options = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin"):
        parser.error("Use a Mac QA environment with Python 3.12 -IB")
    os.umask(0o077)
    print(json.dumps(experiment(options.kit, release=options.release), indent=2, sort_keys=True))
