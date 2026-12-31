"""Check the staff kit against the delivery catalog, actual program sources and offline browser."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from scripts import build_first_class_intake as intake, first_class_receiving as recipient
from scripts.maintenance import stable_run
from scripts.portal_installer import installed_check
from scripts.qa_files import _cli_path, _read, _require

ERROR = "수업 서버 설치 안내, CPU 선택과 설치 대조 기록을 확인하세요."
PIN = "SHA256:" + "A" * 43
RELEASE = intake.FIRST_CLASS


def inventory(media):
    """Compare the six members of each real ZIP, one in memory at a time. Never sign or execute it."""
    delivery = intake.classroom
    plans = recipient.profiles()
    server = delivery.ops
    rows = intake._orders(_read(media / intake.PROFILE.catalog / "delivery.json", 65536))
    for ed, archive in server.reviewed(media, release=RELEASE).items():
        source = server.verified_server(BytesIO(archive), ed, intake.PROFILE.servers[ed])
        manifest = json.loads(source["source/.autograde-source-manifest.json"])
        wheel, = (name for name in manifest if name.endswith(".whl"))
        body = source["source/" + wheel]
        installed = dict(manifest_sha256=sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
                         wheel_sha256=sha256(body).hexdigest(), source_files=len(manifest),
                         python_files=len(installed_check._package_files(body, manifest)))
        for cpu in delivery.ARCHES:
            key = ed + "-" + cpu
            row = rows[ed, cpu]
            _require(plans[key]["installed"] == installed, ERROR)
            with BytesIO() as data:
                actual = delivery.assemble(media, ed, cpu, data, release=RELEASE)
                _require(actual == row and sha256(data.getbuffer()).hexdigest() == row["sha256"], ERROR)
                with ZipFile(data) as package:
                    _require(len(package.infolist()) == 6 and set(package.namelist()) == plans[key]["members"].keys(), ERROR)
                    for name, pin in plans[key]["members"].items():
                        with package.open(name) as item:
                            _require(file_digest(item, "sha256").hexdigest() == pin, ERROR)
    return rows


def sample(ed, cpu, row, catalog):
    # Browser-only synthetic UI fixture. Never write it to a file or present it as release evidence.
    return dict(ok=True, schema="autograde.guided-receipt.v1", action="installed", release=RELEASE,
                edition=ed, arch=cpu, manifest_sha256=catalog, publisher_fingerprint=PIN,
                signature_verified=True, artifacts={row["name"]: row["sha256"]},
                verified_at_utc="2026-01-01T00:00:00+00:00", installed=recipient.profiles()[ed + "-" + cpu]["installed"],
                receipt_signed=False, production_approved=False)


def select(page, body):
    with page.expect_file_chooser() as opened:
        page.locator("#open").click()
    opened.value.set_files(dict(name="installed.json", mimeType="application/json", buffer=body))
    page.wait_for_function("""()=>document.querySelector('#alert').textContent ||
        !document.querySelector('#print').disabled""")


def layout(page):
    _require(page.evaluate("""()=>document.documentElement.scrollWidth <= innerWidth &&
        [...document.querySelectorAll('a[href^="#"]')].every(a=>document.getElementById(a.hash.slice(1)))"""), ERROR)


def inspect(page, url, ed, cpu, row, catalog, *, failures):
    key = f"{ed}-{cpu}"
    page.goto(url)
    _require(not page.locator("#choice").is_visible(), ERROR)
    page.select_option("#edition", ed)
    _require(not page.locator("#choice").is_visible(), ERROR)
    page.select_option("#cpu", cpu)
    layout(page)
    _require(page.inner_text("#filename") == row["name"] and page.inner_text("#digest") == row["sha256"]
             and "--expect " + key in page.inner_text("#installed")
             and page.locator("#google").is_visible() == (ed == "google"), ERROR)
    page.locator("a[data-handover]:visible").first.click()
    page.wait_for_selector("#pin")
    _require(page.input_value("#arch") == cpu and page.input_value("#edition") == ed
             and page.locator("#print").is_disabled(), ERROR)
    _require("--expect " + key in page.locator("#command").text_content(), ERROR)
    layout(page)
    if failures:
        page.locator("details summary").click()
        # Simulate a browser without clipboard permission. Do not write the system clipboard.
        page.evaluate("""() => Object.defineProperty(navigator,'clipboard',{value:undefined})""")
        page.get_by_role("button", name="명령 복사").click()
        _require(page.evaluate("String(getSelection())===document.querySelector('#command').textContent")
                 and "Ctrl+C" in page.inner_text(".command-bar small"), ERROR)
    record = sample(ed, cpu, row, catalog)
    page.click("#open")
    _require(page.inner_text("#alert") and page.evaluate("document.activeElement.id") == "pin", ERROR)
    page.fill("#pin", PIN)
    if failures:
        for bad in [b'{}', b'{' * 16385, b'{"ok":true,' + json.dumps(record).encode()[1:],
                    *(json.dumps(dict(record, **mutation)).encode() for mutation in (
                       dict(release="invalid"), dict(arch="unknown"), dict(action="prepare"),
                       dict(edition="invalid"), dict(artifacts={}), dict(signature_verified=False),
                       dict(installed=dict(record["installed"], python_files=1)),
                       dict(publisher_fingerprint="SHA256:" + "B" * 43), dict(production_approved=True),
                       dict(verified_at_utc="2026-02-31T00:00:00+00:00"), dict(extra="private-value")))]:
            select(page, bad)
            _require(page.locator("#print").is_disabled() and page.inner_text("#alert")
                     and "private-value" not in page.inner_text("body") and not page.locator("#tasks input:enabled").count(), ERROR)
    select(page, json.dumps(record, sort_keys=True).encode())
    _require(page.locator("#print").is_enabled() and not page.inner_text("#alert"), ERROR)
    checks = page.locator("#tasks input")
    _require(checks.count() == 9 + int(ed == "google"), ERROR)
    for item in checks.all():
        item.check()
    _require(page.get_attribute("#count", "data-done") == "yes" and "운영 승인" in page.inner_text("#next"), ERROR)
    page.emulate_media(media="print")
    _require(not page.locator("#pin").is_visible() and page.locator("#identity").is_visible(), ERROR)
    page.emulate_media(media="screen")
    page.fill("#pin", "")
    _require(page.locator("#print").is_disabled() and not page.locator("#tasks input:checked").count(), ERROR)
    page.click("#back")
    page.wait_for_selector("#cpu")
    _require(page.input_value("#cpu") == cpu and page.input_value("#edition") == ed, ERROR)
    _require(page.evaluate("""()=>[...document.querySelectorAll('header a')].map(a=>a.textContent)
        .join(',')==='장비 준비,파일 수령,복구 준비,현장 점검'"""), ERROR)
    page.select_option("#cpu", "")
    _require(not page.locator("#choice").is_visible() and not page.locator("#lesson").is_visible(), ERROR)


def browser(folder, rows):
    from playwright.sync_api import sync_playwright
    catalog = sha256(_read(folder / "delivery.json", 65536)).hexdigest()
    with sync_playwright() as pw:
        driver = pw.chromium.launch(channel="chrome")
        errors = []
        try:
            for width, theme in ((375, "light"), (375, "dark"), (1366, "light"), (1366, "dark")):
                for (ed, cpu), row in rows.items():
                    page = driver.new_page(offline=True, viewport=dict(width=width, height=820), color_scheme=theme)
                    page.set_default_timeout(4000)
                    page.on("pageerror", lambda _: errors.append("script"))
                    page.on("request", lambda req: None if req.url.startswith(folder.as_uri() + "/") else errors.append("network"))
                    try:
                        inspect(page, (folder / "START.html").as_uri(), ed, cpu, row, catalog,
                                failures=(width, theme, ed, cpu) == (375, "light", "standard", "amd64"))
                        _require(not errors, ERROR)
                    finally:
                        page.close()
        finally:
            driver.close()
    return driver.version


def run(media, output):
    root = media / intake.FOLDER
    digest = intake.publish(media, root, verify=True)["sha256sums"]
    with stable_run.attempt(output, media, retry_key=digest) as (scratch, record):
        if scratch is not None:
            rows = inventory(media)
            version = browser(root, rows)
            _require(intake.publish(media, root, verify=True)["sha256sums"] == digest, ERROR)
            record.update(passed=True, production_approved=False, synthetic_browser_records=True,
                          signed_delivery=False, release=RELEASE, cpu_editions=4, checked_zip_members=24,
                          browser=version, layouts=16, rejected_records=14, intake_sha256=digest)
    print(_read(output / "summary.json", 8192).decode())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    os.umask(0o077)
    run(**vars(parser.parse_args()))
