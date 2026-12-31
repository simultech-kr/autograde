"""Verify the actual first-install ZIP, its offline page and guided Mac receipt using only test keys."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_service_order_receipt as receipt
from scripts import build_service_first as kit
from scripts.qa_files import _cli_path
from playwright.sync_api import sync_playwright

order = kit.order


def screen(page_file):
    url = page_file.as_uri()
    events, layouts = [], 0
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        with browser.new_context(offline=True, service_workers="block", accept_downloads=False) as ctx:
            ctx.on("request", lambda r: events.append("request") if r.url != url else None)
            ctx.on("weberror", lambda _: events.append("error"))
            ctx.on("console", lambda m: events.append("error") if m.type == "error" else None)
            page = ctx.new_page()
            page.set_default_timeout(3500)
            page.goto(url)
            assert page.locator("#mac").is_checked()
            for width in (320, 390, 768, 1280):
                page.set_viewport_size({"width": width, "height": 810})
                for mode in ("dark", "light"):
                    page.emulate_media(color_scheme=mode)
                    for chosen, hidden in (("ubuntu", "mac"), ("mac", "ubuntu")):
                        page.locator(f'label[for="{chosen}"]').click()
                        assert page.locator("#" + chosen).is_checked()
                        assert page.locator("." + hidden + ":visible").count() == 0
                        assert page.locator("pre." + chosen + ":visible").count() == 2
                        host = "macos" if chosen == "mac" else "ubuntu"
                        text = page.locator("main").inner_text()
                        assert "institution-" + host + ".example.json" in text and host + ".sh setup-status" in text
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        layouts += 1
            for link in page.locator("nav a").all():
                anchor = link.get_attribute("href")
                assert anchor.startswith("#") and page.locator(anchor).count() == 1
                link.click()
                assert page.url == url + anchor and page.locator(anchor).is_visible()
            commands = page.locator("pre").all_text_contents()
            assert len(commands) == 6 and not ctx.cookies() and len(ctx.pages) == 1
            for snippet in commands:
                subprocess.run(["/bin/bash", "-n"], input=snippet, text=True, check=True)
            assert not events
    return dict(layouts=layouts, chrome=version, navigation=4, shell_syntax=6, external_requests=0)


def trial(media, work, edition, tool, pin):
    choice = "1" if edition == "standard" else "2"
    delivery, ready = work / "받은 자료", work / "새 준비 폴더"
    args = ["issue", "--media", media, "--desk", media / order.FOLDER, "--expect", edition,
            "--target", "macos-arm64", "--fingerprint", pin, "--output", delivery,
            "--signature", work.parent / "server.sig", "--offline-signature", work.parent / "offline.sig",
            "--public-key", work.parent / "trial.pub"]
    issued = receipt.invoke(work, order.__file__, *args)
    assert issued["orders_created"] == 1
    before = receipt.snapshot(delivery)

    def run(*inputs, success=False):
        child = subprocess.run([sys.executable, "-ISB", "receive.py"], cwd=tool, timeout=90,
                               input="\n".join(map(str, inputs)) + "\n", text=True, capture_output=True)
        assert child.returncode == int(not success) and pin not in child.stdout + child.stderr
        assert "Traceback" not in child.stderr and (not child.stderr) == success
        assert not list(work.glob(".ag-receive-*"))
        return child.stdout

    run(choice, delivery, "incorrect")
    run(choice, delivery, pin[:7] + ("B" if pin[7] == "A" else "A") + pin[8:])
    run("1" if choice == "2" else "2", delivery, pin)
    run(choice, delivery, pin, ready, "0")
    assert not os.path.lexists(ready)
    out = run(choice, delivery, pin, ready, "1", success=True)
    files = [p for p in ready.rglob("*") if p.is_file()]
    assert len(files) == order.cache.lab.PREPARED_COUNTS[edition] and f"{len(files)}개 준비 완료" in out
    assert order.digest((ready / "Portal-Offline.pyz").read_bytes()) == issued["artifacts"][
        "Portal-Offline-" + edition + "-macos-arm64.pyz"]
    assert order.digest((ready / "portal-offline.html").read_bytes()) == issued["artifacts"][
        "Guide-" + edition + "-macos-arm64.html"]
    prepared = receipt.snapshot(ready)
    run(choice, delivery, pin, ready, "1")
    assert receipt.snapshot(ready) == prepared and receipt.snapshot(delivery) == before
    receipt.private(ready)
    return dict(choices=choice, prepared_files=len(files), order_unchanged=True, duplicate_refused=True,
                invalid_pin_refused=True, wrong_signer_refused=True, different_edition_refused=True,
                cancel_clean=True, scratch_bytes=sum(s.st_size for p in work.rglob("*")
                                                     if stat.S_ISREG((s := p.lstat()).st_mode)))


def check(media, archive):
    assert order.offline.local_target() == "macos-arm64"
    proof = kit.build(media, archive, check=True)
    with TemporaryDirectory(prefix="ag-first-") as folder:
        root = Path(folder).resolve(strict=True)
        tool = root / "수령 안내"
        tool.mkdir(mode=0o700)
        with ZipFile(archive) as bundle:
            assert len(bundle.namelist()) == 4 and set(bundle.namelist()) == {
                order.TOOL, "receive.py", "START.html", "SHA256SUMS"}
            for name in bundle.namelist():
                (tool / name).write_bytes(bundle.read(name))
        page = screen(tool / "START.html")
        initial = receipt.snapshot(tool)
        catalogs = {"server": (media / order.original.FOLDER / "delivery.json").read_bytes(),
                    "offline": (media / order.FOLDER / "offline.json").read_bytes()}
        pin, _ = receipt.sign(root, catalogs)
        results = {}
        for ed in order.intake.EDITIONS:
            with TemporaryDirectory(dir=root) as directory:
                results[ed] = trial(media, Path(directory), ed, tool, pin)
            assert not Path(directory).exists()
        assert initial == receipt.snapshot(tool)
        (tool / order.TOOL).write_bytes(b"changed test copy")
        damaged = subprocess.run([sys.executable, "-ISB", "receive.py"], cwd=tool, capture_output=True,
                                 text=True, stdin=subprocess.DEVNULL, timeout=10)
        assert damaged.returncode == 1 and "지문이 다릅니다" in damaged.stderr and not damaged.stdout
    assert not root.exists()
    return dict(passed=True, release=order.intake.RELEASE, zip_sha256=proof["zip_sha256"],
                screen=page, editions=results, temporary_removed=True, changed_receiver_refused=True,
                synthetic_signer=True, installed=False, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--archive", type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.getuid() == os.geteuid() != 0):
        cli.error("Run with Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(args.media, args.archive or args.media / kit.ZIP), sort_keys=True, indent=2))
